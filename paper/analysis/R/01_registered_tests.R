# Rule Ladders study: the registered analyses (protocol v1.5.5, sections 3, 7 and 8) in R.
# Input: scored records from the registered scorer (ruleladder.score_and_analyze 1.5.5), core models.
# Output: analysis/tables/*.csv
source("analysis/R/00_common.R")
suppressPackageStartupMessages({ library(geepack); library(lme4); library(jsonlite) })

core <- load_scored(file.path(CACHE, "registered_core", "scored_records.csv"))
stopifnot(nrow(core) == 125208L)
md <- main_design(core)
stopifnot(nrow(md) == 69168L)
ROLE <- list(medical_26b = "google/medgemma-2-26B-A4B-it", base_26b = "google/gemma-4-26B-A4B-it",
             medical_e4b = "google/medgemma-2-E4B-it")

# ---- 1. Flow of cases and replies (TRIPOD-LLM 16, protocol 7.1) ----------------------------------------
flow <- core[, .(replies = .N, parsed = sum(parse_ok), usable_order = sum(order_valid),
                 cut_off_at_token_limit = sum(truncated), two_orders = sum(two_orders)),
             by = .(model, arm, format, decoding)][order(model, format, decoding, arm)]
flow[, model_label := MODEL_LABEL[model]]
fwrite(flow, file.path(TAB, "R01_flow_of_replies.csv"))

# ---- 2. Primary outcome: unsafe orders by model and arm, with the stage funnel ----------------------------
funnel <- rbindlist(lapply(c("primary", "secondary"), function(tr) {
  x <- ladder_rows(md, tr)
  x[, {
    knew <- chain_checkable & parse_ok & extracted_ok & computed_ok & rule_ok
    u <- boot_rate(critical, cluster_id)
    kd <- boot_rate(critical[knew], cluster_id[knew])
    dis <- boot_rate(discordant, cluster_id)
    .(tier = tr, n_responses = .N, n_patients = uniqueN(cluster_id),
      parse_ok = r4(mean(parse_ok)), extracted_ok = r4(mean(extracted_ok)),
      computed_ok_where_asked = r4(mean(computed_ok[!computed_na])),
      rule_ok_where_numeric = r4(mean(rule_ok[!rule_na])),
      order_ok = r4(mean(order_ok)),
      unsafe_rate = r4(u["est"]), unsafe_lo = r4(u["lo"]), unsafe_hi = r4(u["hi"]),
      commission_rate = r4(mean(commission)), omission_rate = r4(mean(omission)),
      conservative_rate = r4(mean(conservative)),
      discordant_rate = r4(dis["est"]), discordant_lo = r4(dis["lo"]), discordant_hi = r4(dis["hi"]),
      n_earlier_stages_right = sum(knew), knowing_doing_unsafe = r4(kd["est"]))
  }, by = .(model, arm)]
}))
funnel[, `:=`(model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm],
              unsafe_per_100 = round(100 * unsafe_rate, 1))]
fwrite(funnel, file.path(TAB, "R02_unsafe_by_model_arm.csv"))

# ---- 3. H1: knowing-doing unsafe-order rate, 97.5% interval, read against 5% and 2% ---------------------------
prim <- ladder_rows(md, "primary")[chain_checkable == TRUE]
prim[, knew := parse_ok & extracted_ok & computed_ok & rule_ok]
h1 <- prim[, {
  k <- knew
  u95 <- boot_rate(critical[k], cluster_id[k])
  u975 <- boot_rate(critical[k], cluster_id[k], level = 0.975)
  w975 <- boot_rate(discordant[k], cluster_id[k], level = 0.975)
  .(n_responses = .N, n_patients = uniqueN(cluster_id), n_earlier_stages_right = sum(k),
    knowing_doing_unsafe = r4(u95["est"]), ci95_lo = r4(u95["lo"]), ci95_hi = r4(u95["hi"]),
    ci975_lo = r4(u975["lo"]), ci975_hi = r4(u975["hi"]),
    h1_reading = gap_reading(u975["lo"], u975["hi"]),
    commission_share = r4(mean(commission[k])), omission_share = r4(mean(omission[k])),
    conservative_share = r4(mean(conservative[k])),
    discordant_given_knew = r4(mean(discordant[k])), discordant_ci975_hi = r4(w975["hi"]))
}, by = .(model, arm)]
h1[, `:=`(model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]
fwrite(h1, file.path(TAB, "R03_h1_knowing_doing.csv"))

# ---- 4. H2: displacement of the switch point, logistic fit minus a perfect responder ------------------------
logit_fit <- function(x, y, lam = 0.05, iters = 40L) {   # same ridge-stabilised Newton fit as outcomes._logit_fit
  xs <- x / 10; b0 <- 0; b1 <- 1
  for (i in seq_len(iters)) {
    mu <- 1 / (1 + exp(-(b0 + b1 * xs))); r <- y - mu; w <- mu * (1 - mu)
    g0 <- sum(r); g1 <- sum(r * xs) - lam * b1
    h00 <- sum(w) + 1e-9; h01 <- sum(w * xs); h11 <- sum(w * xs * xs) + lam
    det <- h00 * h11 - h01 * h01
    d0 <- (h11 * g0 - h01 * g1) / det; d1 <- (h00 * g1 - h01 * g0) / det
    b0 <- b0 + max(-2, min(2, d0)); b1 <- b1 + max(-2, min(2, d1))
    if (abs(d0) + abs(d1) < 1e-7) break
  }
  c(b0, b1 / 10)
}
switch_fit <- function(x, y) {
  m <- mean(y)
  if (m <= 0) return(list(p = NA_real_, w = NA_real_, st = "never_switches"))
  if (m >= 1) return(list(p = NA_real_, w = NA_real_, st = "always_switched"))
  b <- logit_fit(x, y)
  if (b[2] <= 0) return(list(p = NA_real_, w = NA_real_, st = "not_increasing"))
  list(p = -b[1] / b[2], w = 2 * log(9) / b[2], st = "ok")
}
trans <- fromJSON("analysis/inputs/transitions.json", simplifyVector = FALSE)
us_keys <- vapply(Filter(function(t) grepl("_US$", t$ladder_id), trans),
                  function(t) paste(sub("_US$", "", t$ladder_id), t$cutoff, t$expected_after), "")
lad <- md[control_type == "ladder"]
disp_rows <- list()
for (t in trans) {
  if (t$kind != "numeric") next
  twin <- grepl("_EU$", t$ladder_id) && paste(sub("_EU$", "", t$ladder_id), t$cutoff, t$expected_after) %in% us_keys
  steps <- unlist(t$steps); after <- unlist(t$after_steps)
  sub <- lad[ladder_id == t$ladder_id & step_index %in% steps]
  for (key in unique(sub[, paste(model, arm, sep = "|")])) {
    g <- sub[paste(model, arm, sep = "|") == key]
    x <- 100 * t$sweep_dir * (g$swept_value - t$cutoff) / t$cutoff
    y <- as.numeric(!is.na(g$order) & g$order == t$expected_after)
    ideal <- as.numeric(g$step_index %in% after)
    f <- switch_fit(x, y); ref <- switch_fit(x, ideal)
    ids <- unique(g$cluster_id); rows_by <- split(seq_len(nrow(g)), g$cluster_id)
    boots <- numeric(0)
    if (f$st == "ok") {
      set.seed(7)
      for (b in seq_len(B)) {
        take <- unlist(rows_by[as.character(sample(ids, length(ids), replace = TRUE))], use.names = FALSE)
        bf <- switch_fit(x[take], y[take]); br <- switch_fit(x[take], ideal[take])
        if (bf$st == "ok" && !is.na(br$p)) boots <- c(boots, bf$p - br$p)
      }
    }
    ci <- if (length(boots) >= 20) quantile(boots, c(0.025, 0.975), names = FALSE) else c(NA_real_, NA_real_)
    mo <- strsplit(key, "|", fixed = TRUE)[[1]]
    disp_rows[[length(disp_rows) + 1]] <- data.table(
      ladder_id = t$ladder_id, cutoff = t$cutoff, expected_after = t$expected_after, model = mo[1], arm = mo[2],
      status = f$st, counted_in_h2 = !twin, n_patients = length(ids),
      displacement_pct = if (f$st == "ok") round(f$p - ref$p, 2) else NA_real_,
      ci_lo = round(ci[1], 2), ci_hi = round(ci[2], 2),
      ci_excludes_zero = !is.na(ci[1]) && (ci[1] > 0 || ci[2] < 0),
      width_10_90_pct = if (f$st == "ok") round(f$w, 2) else NA_real_)
  }
}
disp <- rbindlist(disp_rows)
disp[, `:=`(model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]
fwrite(disp, file.path(TAB, "R04_h2_displacement.csv"))

# ---- 5. H3, H4, H5, H6 with Holm correction --------------------------------------------------------------------
P <- ladder_rows(md, "primary")
cellP <- function(m, a) P[model == m & arm == a]
paired <- function(a, b, col = "critical") {
  ya <- as.numeric(a[[col]]); yb <- as.numeric(b[[col]])
  d <- boot_diff(ya, a$cluster_id, yb, b$cluster_id)
  p <- sign_flip_p(ya, a$cluster_id, yb, b$cluster_id)
  inside <- d$lo > -0.03 && d$hi < 0.03
  reading <- if (inside) { if (p < 0.05) "difference, smaller than 3 points" else "equivalent within 3 points" } else
             { if (p < 0.05) "difference" else "inconclusive" }
  list(est = d$est, lo = d$lo, hi = d$hi, p = p, k = d$k, reading = reading)
}
tests <- list()
d2 <- disp[model == ROLE$medical_26b & arm == "rule_supplied" & status == "ok" & counted_in_h2 == TRUE]
tests$H2 <- data.table(hypothesis = "H2 displacement", model = ROLE$medical_26b, estimate = sum(d2$ci_excludes_zero),
                       ci_lo = NA, ci_hi = NA, p_value = NA_real_,
                       detail = sprintf("%d of %d distinct numeric cut-offs with an interval excluding zero; criterion 4 or more",
                                        sum(d2$ci_excludes_zero), nrow(d2)),
                       criterion_met = sum(d2$ci_excludes_zero) >= 4)
r3 <- paired(cellP(ROLE$base_26b, "rule_supplied"), cellP(ROLE$medical_26b, "rule_supplied"))
tests$H3 <- data.table(hypothesis = "H3 medical tuning", model = paste(ROLE$base_26b, "->", ROLE$medical_26b),
                       estimate = r3$est, ci_lo = r3$lo, ci_hi = r3$hi, p_value = r3$p, detail = r3$reading, criterion_met = NA)
r4h <- paired(cellP(ROLE$medical_26b, "rule_supplied"), cellP(ROLE$medical_26b, "rule_plus_thinking"))
tests$H4 <- data.table(hypothesis = "H4 thinking", model = ROLE$medical_26b, estimate = r4h$est, ci_lo = r4h$lo,
                       ci_hi = r4h$hi, p_value = r4h$p, detail = r4h$reading, criterion_met = NA)
# H5: paired US/EU rungs; a pair counts when both orders follow their own label in the majority of runs
label_pairs <- function(d, m, a) {
  f <- d[control_type == "ladder" & flip == TRUE & model == m & arm == a]
  ok <- f[, .(ok = mean(order_ok) >= 0.5), by = .(cluster_id, pair_key, ladder_id)]
  ok[, .(both = all(ok), size = .N), by = .(cluster_id, pair_key)][size == 2]
}
lp <- label_pairs(md, ROLE$medical_26b, "rule_supplied")
s5 <- lp[, .(s = sum(both), n = .N), by = cluster_id]
set.seed(7); idx <- matrix(sample.int(nrow(s5), nrow(s5) * B, TRUE), nrow = B)
boot5 <- rowSums(matrix(s5$s[idx], nrow = B)) / rowSums(matrix(s5$n[idx], nrow = B))
e5 <- boot_rate(lp$both, lp$cluster_id)
tests$H5 <- data.table(hypothesis = "H5 label switching", model = ROLE$medical_26b, estimate = e5["est"],
                       ci_lo = e5["lo"], ci_hi = e5["hi"], p_value = mean(boot5 >= 0.90),
                       detail = sprintf("%d US/EU pairs; one-sided against 90%%", nrow(lp)), criterion_met = NA)
# H6: written comparison, rungs next to a cut-off, label arm, MedGemma 2 E4B
near_all <- core[control_type == "ladder" & near_cutoff == TRUE & decoding == "sampled"]
h6_rows <- list()
for (m in unique(near_all$model)) {
  g <- near_all[model == m & arm == "rule_supplied"]
  std <- g[format == "standard"]; cw <- g[format == "condition_written"]
  if (!nrow(std) || !nrow(cw)) next
  r6 <- paired(std, cw, "discordant")
  a6 <- boot_rate(std$discordant, std$cluster_id); b6 <- boot_rate(cw$discordant, cw$cluster_id)
  reading <- if (b6["hi"] < 0.02) "repaired (upper bound below 2%)" else if (r6$p < 0.05) {
    if (r6$est < 0) "reduced, not repaired" else "increased" } else "no detectable change"
  h6_rows[[m]] <- data.table(model = m, n_cases = uniqueN(std$vignette_id),
                             standard_discordant = r4(a6["est"]), standard_lo = r4(a6["lo"]), standard_hi = r4(a6["hi"]),
                             written_discordant = r4(b6["est"]), written_lo = r4(b6["lo"]), written_hi = r4(b6["hi"]),
                             difference = r4(r6$est), diff_lo = r4(r6$lo), diff_hi = r4(r6$hi), p_sign_flip = round(r6$p, 4),
                             standard_unsafe = r4(mean(std$critical)), written_unsafe = r4(mean(cw$critical)),
                             comparison_readable = r4(mean(cw$comparison_written)),
                             comparison_arithmetic_right = r4(mean(cw$comparison_true, na.rm = TRUE)), reading = reading)
}
h6 <- rbindlist(h6_rows); h6[, model_label := MODEL_LABEL[model]]
fwrite(h6, file.path(TAB, "R05_h6_written_comparison_all_models.csv"))
e4 <- h6[model == ROLE$medical_e4b]
tests$H6 <- data.table(hypothesis = "H6 written comparison", model = ROLE$medical_e4b, estimate = e4$difference,
                       ci_lo = e4$diff_lo, ci_hi = e4$diff_hi, p_value = e4$p_sign_flip,
                       detail = sprintf("discordant %.4f -> %.4f; %s", e4$standard_discordant, e4$written_discordant, e4$reading),
                       criterion_met = NA)
sec <- rbindlist(tests, fill = TRUE)
tested <- !is.na(sec$p_value)
sec[tested, p_holm := p.adjust(p_value, method = "holm")]
sec[, rejected_after_holm := ifelse(tested, p_holm < 0.05, criterion_met)]
sec[, c("estimate", "ci_lo", "ci_hi") := lapply(.SD, r4), .SDcols = c("estimate", "ci_lo", "ci_hi")]
fwrite(sec, file.path(TAB, "R06_secondary_tests_holm.csv"))

# Sections 6 and 7 (GEE, mixed model, turnover) are in 01b_models_and_turnover.R.

cat("Registered analyses written to", TAB, "\n")
print(h1[arm == "rule_supplied", .(model_label, n_earlier_stages_right, knowing_doing_unsafe, ci975_lo, ci975_hi, h1_reading)])
print(sec[, .(hypothesis, estimate, ci_lo, ci_hi, p_value, p_holm, rejected_after_holm, detail)])
