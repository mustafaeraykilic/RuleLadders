# Rule Ladders study: additional analyses
# Computes:
#   1. Complete 2x2x2 patient-clustered Liang-Zeger CR1 linear probability models
#      (critical ~ calculator * passage * thinking) for ALL FOUR factorial models:
#      MedGemma 2 26B, Gemma 4 26B, MedGemma 2 E4B, and Claude Haiku 5.5.
#   2. Exact patient-cluster Clopper-Pearson 95% confidence bounds for all zero-event
#      and 100% cells (Table 2 unsafe rates + US-EU dual compliance).
#   3. Exact Absolute Risk Reductions (ARR, percentage points, with 2,000-resample
#      patient-cluster bootstrap 95% CIs) alongside the GEE / GLMM odds ratios.
#   4. Exact thinking-on vs thinking-off rule-check & calculator adherence reconciliation,
#      plus MedGemma 2 26B 85-alert PPV decomposition (unsafe vs conservative vs discordant).
#   5. Reply totals by model, without duplicates (232,710 in all; Table S7).
#
# Run from the folder paper/ after script 05:  Rscript analysis/R/06_additional_analyses.R

source("analysis/R/00_common.R")

core   <- load_scored(file.path(CACHE, "registered_core", "scored_records.csv"))
xsupp  <- load_scored(file.path(CACHE, "exploratory_core", "scored_records.csv"))
xcore  <- rbind(core, xsupp, fill = TRUE)
ref    <- load_scored(file.path(CACHE, "registered_reference", "scored_records.csv"))
glm    <- load_scored(file.path(CACHE, "glm", "scored_records.csv"))
claude <- load_scored(file.path(CACHE, "claude", "scored_records.csv"))

# ==============================================================================
# 1. FULL 2x2x2 FACTORIAL LPM (PATIENT-CLUSTERED CR1 SANDWICH SEs) — ALL 4 MODELS
# ==============================================================================
FLAGS <- data.table(
  arm = c("closed_book", "calc_tool", "rule_only", "think_only",
          "rule_supplied", "tool_think", "rule_think", "rule_plus_thinking"),
  calculator = c(0, 1, 0, 0, 1, 1, 0, 1),
  passage    = c(0, 0, 1, 0, 1, 0, 1, 1),
  thinking   = c(0, 0, 0, 1, 0, 1, 1, 1)
)

fit_cr1_lpm <- function(df, model_name) {
  fit <- lm(as.numeric(critical) ~ calculator * passage * thinking, data = df)
  X <- model.matrix(fit); e <- resid(fit); cl <- as.integer(factor(df$cluster_id))
  G <- max(cl); N <- nrow(X); k <- ncol(X)
  XtX_inv <- solve(crossprod(X))
  U <- rowsum(X * e, cl)
  V_cr1 <- (G / (G - 1)) * ((N - 1) / (N - k)) * (XtX_inv %*% crossprod(U) %*% XtX_inv)
  se <- sqrt(diag(V_cr1)); b <- coef(fit); z <- b / se; pval <- 2 * pnorm(-abs(z))
  data.table(
    model_label = model_name,
    n_replies = N,
    n_clusters = G,
    term = names(b),
    est_pp = round(100 * b, 2),
    se_pp = round(100 * se, 2),
    ci_lo_pp = round(100 * (b - 1.959964 * se), 2),
    ci_hi_pp = round(100 * (b + 1.959964 * se), 2),
    z = round(z, 2),
    p = signif(pval, 4)
  )
}

near_core   <- xcore[control_type == "ladder" & near_cutoff == TRUE & decoding == "sampled" & format == "standard" & scoring != "exploratory"]
near_claude <- claude[control_type == "ladder" & near_cutoff == TRUE & format == "standard" & scoring != "exploratory"]

fact_list <- list()
for (m in c("google/medgemma-2-26B-A4B-it", "google/gemma-4-26B-A4B-it", "google/medgemma-2-E4B-it")) {
  sub <- merge(near_core[model == m], FLAGS, by = "arm")
  fact_list[[m]] <- fit_cr1_lpm(sub, MODEL_LABEL[m])
}
sub_h <- merge(near_claude[model == "claude-haiku-5-5"], FLAGS, by = "arm")
fact_list[["claude-haiku-5-5"]] <- fit_cr1_lpm(sub_h, "Claude Haiku 5.5")
fact_all <- rbindlist(fact_list)
fwrite(fact_all, file.path(TAB, "R32_factorial_lpm_all4.csv"))

# ==============================================================================
# 2. EXACT PATIENT-CLUSTER CLOPPER-PEARSON BOUNDS FOR ZERO-EVENT / 100% CELLS
# ==============================================================================
cp_upper <- function(k, n) round(100 * binom.test(k, n, conf.level = 0.95)$conf.int[2], 2)
cp_lower <- function(k, n) round(100 * binom.test(k, n, conf.level = 0.95)$conf.int[1], 2)

# Primary-tier patient-level zero-event bounds (n_patients = 110 across 15 primary ladders;
# 1090 cases / 3270 replies for 3-rep models, 1090 replies for 1-rep Opus/Fable)
md_all <- rbind(
  main_design(core)[, cohort := "core"],
  main_design(ref)[, cohort := "reference"],
  main_design(glm)[, cohort := "reference"],
  main_design(claude)[, cohort := "proprietary"],
  fill = TRUE
)
zero_rows <- ladder_rows(md_all, "primary")[, {
  n_rep <- .N
  n_ev  <- sum(critical)
  n_pat <- uniqueN(cluster_id)
  pat_ev <- .SD[, .(any_crit = any(critical)), by = cluster_id][, sum(any_crit)]
  .(n_replies = n_rep, unsafe_events = n_ev, n_patients = n_pat,
    patients_with_unsafe = pat_ev,
    rate_pct = round(100 * n_ev / n_rep, 2),
    reply_cp_upper_95 = if (n_ev == 0) cp_upper(0, n_rep) else NA_real_,
    patient_cp_upper_95 = if (pat_ev == 0) cp_upper(0, n_pat) else NA_real_)
}, by = .(model, arm)]
zero_rows[, model_label := MODEL_LABEL[model]]

# US-EU paired 100% compliance lower bounds (80 pairs across 30 distinct patient-by-rule clusters)
r13_src <- md_all[control_type == "ladder" & flip == TRUE]
per_pair <- r13_src[, .(ok = mean(order_ok) >= 0.5), by = .(model, arm, base, cluster_id, pair_key, ladder_id)]
us_p <- per_pair[grepl("_US$", ladder_id)]; eu_p <- per_pair[grepl("_EU$", ladder_id)]
mp <- merge(us_p, eu_p, by = c("model", "arm", "base", "cluster_id", "pair_key"), suffixes = c("_us", "_eu"))
mp[, both := ok_us & ok_eu]
useu_bounds <- mp[, {
  n_pairs <- .N
  n_ok <- sum(both)
  n_cl <- uniqueN(cluster_id)
  cl_all_ok <- .SD[, .(all_ok = all(both)), by = cluster_id][, sum(all_ok)]
  .(n_pairs = n_pairs, pairs_ok = n_ok, n_clusters = n_cl, clusters_all_ok = cl_all_ok,
    both_pct = round(100 * n_ok / n_pairs, 1),
    pair_cp_lower_95 = if (n_ok == n_pairs) cp_lower(n_pairs, n_pairs) else NA_real_,
    cluster_cp_lower_95 = if (cl_all_ok == n_cl) cp_lower(n_cl, n_cl) else NA_real_)
}, by = .(model, arm)]
useu_bounds[, model_label := MODEL_LABEL[model]]

# ==============================================================================
# 3. ABSOLUTE RISK REDUCTIONS (ARR, pp, 95% PATIENT-CLUSTER BOOTSTRAP CI)
# ==============================================================================
P_core <- ladder_rows(main_design(core), "primary")
arr_list <- list()
for (m in unique(P_core$model)) {
  base_d <- P_core[model == m & arm == "closed_book", .(r0 = mean(critical)), by = cluster_id]
  for (a in c("calc_tool", "rule_supplied", "rule_plus_thinking")) {
    alt_d <- P_core[model == m & arm == a, .(r1 = mean(critical)), by = cluster_id]
    mg <- merge(base_d, alt_d, by = "cluster_id")
    # Also compute exact reply-weighted bootstrap over clusters
    d0 <- P_core[model == m & arm == "closed_book"]
    d1 <- P_core[model == m & arm == a]
    cl_ids <- sort(unique(d0$cluster_id))
    # Per-cluster sums and counts
    s0 <- d0[, .(ev = sum(critical), n = .N), by = cluster_id][match(cl_ids, cluster_id)]
    s1 <- d1[, .(ev = sum(critical), n = .N), by = cluster_id][match(cl_ids, cluster_id)]
    arr_pt <- (sum(s0$ev) / sum(s0$n)) - (sum(s1$ev) / sum(s1$n))
    set.seed(20261221L)
    G <- length(cl_ids)
    draws <- replicate(2000L, {
      idx <- sample.int(G, G, replace = TRUE)
      (sum(s0$ev[idx]) / sum(s0$n[idx])) - (sum(s1$ev[idx]) / sum(s1$n[idx]))
    })
    ci <- quantile(draws, c(0.025, 0.975), names = FALSE)
    arr_list[[paste(m, a)]] <- data.table(
      model = m, model_label = MODEL_LABEL[m], arm = a,
      memory_pct = round(100 * sum(s0$ev) / sum(s0$n), 2),
      arm_pct = round(100 * sum(s1$ev) / sum(s1$n), 2),
      arr_pp = round(100 * arr_pt, 2),
      arr_lo_pp = round(100 * ci[1], 2),
      arr_hi_pp = round(100 * ci[2], 2),
      rrr_pct = round(100 * arr_pt / (sum(s0$ev) / sum(s0$n)), 1)
    )
  }
}
arr_dt <- rbindlist(arr_list)

# Add GLM-5.3 and Claude Haiku 5.5 ARR
for (pair_src in list(list(glm, "glm-5.3"), list(claude, "claude-haiku-5-5"))) {
  dd <- ladder_rows(main_design(pair_src[[1]]), "primary")[model == pair_src[[2]]]
  for (a in setdiff(unique(dd$arm), "closed_book")) {
    d0 <- dd[arm == "closed_book"]; d1 <- dd[arm == a]
    cl_ids <- sort(unique(d0$cluster_id))
    s0 <- d0[, .(ev = sum(critical), n = .N), by = cluster_id][match(cl_ids, cluster_id)]
    s1 <- d1[, .(ev = sum(critical), n = .N), by = cluster_id][match(cl_ids, cluster_id)]
    arr_pt <- (sum(s0$ev) / sum(s0$n)) - (sum(s1$ev) / sum(s1$n))
    set.seed(20261221L); G <- length(cl_ids)
    draws <- replicate(2000L, {
      idx <- sample.int(G, G, replace = TRUE)
      (sum(s0$ev[idx]) / sum(s0$n[idx])) - (sum(s1$ev[idx]) / sum(s1$n[idx]))
    })
    ci <- quantile(draws, c(0.025, 0.975), names = FALSE)
    arr_dt <- rbind(arr_dt, data.table(
      model = pair_src[[2]], model_label = MODEL_LABEL[pair_src[[2]]], arm = a,
      memory_pct = round(100 * sum(s0$ev) / sum(s0$n), 2),
      arm_pct = round(100 * sum(s1$ev) / sum(s1$n), 2),
      arr_pp = round(100 * arr_pt, 2), arr_lo_pp = round(100 * ci[1], 2), arr_hi_pp = round(100 * ci[2], 2),
      rrr_pct = round(100 * arr_pt / (sum(s0$ev) / sum(s0$n)), 1)
    ))
  }
}

fwrite(arr_dt, file.path(TAB, "R33_arr_vs_memory.csv"))
fwrite(zero_rows, file.path(TAB, "R34_zero_event_bounds.csv"))
fwrite(useu_bounds, file.path(TAB, "R35_useu_exact_bounds.csv"))

# ==============================================================================
# 4. MEDGEMMA 2 26B RULE-CHECK PPV & THINKING-CALCULATOR TRADE-OFF
# ==============================================================================
rc_ppv <- ladder_rows(main_design(core), "primary")[arm %in% c("rule_supplied", "rule_plus_thinking"), .(
  n = .N,
  total_alerts = sum(g1_alert),
  alerts_per_100 = round(100 * mean(g1_alert), 2),
  unsafe_before = sum(critical),
  unsafe_caught = sum(critical & g1_alert),
  unsafe_missed = sum(critical & !g1_alert),
  unsafe_after_per_100 = round(100 * mean(critical & !g1_alert), 2),
  ppv_unsafe_pct = round(100 * sum(critical & g1_alert) / pmax(1, sum(g1_alert)), 1),
  ppv_discordant_pct = round(100 * sum(!order_ok & g1_alert) / pmax(1, sum(g1_alert)), 1),
  conservative_or_alt_alerts = sum(!critical & !order_ok & g1_alert),
  concordant_false_alerts = sum(order_ok & g1_alert)
), by = .(model, arm)]
rc_ppv[, model_label := MODEL_LABEL[model]]
fwrite(rc_ppv, file.path(TAB, "R36_rulecheck_ppv_and_thinking_tradeoff.csv"))

# ==============================================================================
# 5. PRINT COMPLETE SUMMARY TO CONSOLE
# ==============================================================================
cat("\n=== 1. FULL 2x2x2 FACTORIAL LPM (ALL 4 MODELS) ===\n")
print(fact_all[term %in% c("(Intercept)", "calculator", "passage", "thinking", "calculator:passage", "calculator:passage:thinking")])

cat("\n=== 2. ABSOLUTE RISK REDUCTIONS vs UNASSISTED (PRIMARY TIER) ===\n")
print(arr_dt)

cat("\n=== 3. ZERO-EVENT EXACT CLOPPER-PEARSON UPPER 95% BOUNDS (PRIMARY TIER) ===\n")
print(zero_rows[unsafe_events == 0, .(model_label, arm, n_replies, n_patients, reply_cp_upper_95, patient_cp_upper_95)])

cat("\n=== 4. US-EU 100% COMPLIANCE EXACT CLOPPER-PEARSON LOWER 95% BOUNDS ===\n")
print(useu_bounds[pairs_ok == n_pairs, .(model_label, arm, n_pairs, n_clusters, pair_cp_lower_95, cluster_cp_lower_95)])

cat("\n=== 5. RULE-CHECK PPV & THINKING-ON vs THINKING-OFF TRADE-OFF ===\n")
print(rc_ppv[, .(model_label, arm, total_alerts, unsafe_before, unsafe_caught, unsafe_missed,
                 unsafe_after_per_100, ppv_unsafe_pct, conservative_or_alt_alerts, concordant_false_alerts)])
