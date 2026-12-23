# Rule Ladders study: R statistical analysis for GLM-5.3 (4th open-weight reference model)
# and exploratory proprietary Claude 5.x models (Haiku 5.5, Sonnet 5.5, Opus 5.5, Fable 5.2).
# Mirrors 00_common.R / 02_descriptive_and_exploratory.R exactly: 2,000-resample synthetic-patient
# cluster bootstrap CIs, Wilson CIs for controls, paired patient sign-flip tests, and patient-clustered
# linear probability 2x2x2 factorial synergy model (Liang-Zeger sandwich SEs).
#
# Run from the folder paper/ after scripts 01 to 02:  Rscript analysis/R/05_glm_and_claude_analysis.R

source("analysis/R/00_common.R")

GLM_CSV    <- file.path(CACHE, "glm", "scored_records.csv")
CLAUDE_CSV <- file.path(CACHE, "claude", "scored_records.csv")
stopifnot(file.exists(GLM_CSV), file.exists(CLAUDE_CSV))

glm    <- load_scored(GLM_CSV)
claude <- load_scored(CLAUDE_CSV)
glm_md    <- main_design(glm)
claude_md <- main_design(claude)

rate_cols <- function(y, cl, prefix, level = 0.95) {
  e <- boot_rate(y, cl, level = level)
  setNames(as.list(r4(e)), paste0(prefix, c("", "_lo", "_hi")))
}

wilson <- function(x, n, z = 1.959964) {
  if (n == 0) return(c(NA_real_, NA_real_))
  p <- x / n; den <- 1 + z^2 / n
  c(max(0, (p + z^2 / (2 * n) - z * sqrt(p * (1 - p) / n + z^2 / (4 * n^2))) / den),
    min(1, (p + z^2 / (2 * n) + z * sqrt(p * (1 - p) / n + z^2 / (4 * n^2))) / den))
}
mode1 <- function(x) {
  x <- x[!is.na(x) & nzchar(x)]
  if (!length(x)) NA_character_ else names(sort(table(x), decreasing = TRUE))[1]
}

# ==============================================================================
# 1. FUNNEL & PRIMARY/SECONDARY SAFETY SUMMARY (GLM-5.3 + ALL 4 CLAUDE 5 MODELS)
# ==============================================================================
funnel_summary <- function(d, cohort_name) {
  rbindlist(lapply(c("primary", "secondary"), function(tr) {
    ladder_rows(d, tr)[, {
      knew <- chain_checkable & parse_ok & extracted_ok & computed_ok & rule_ok
      u  <- boot_rate(critical, cluster_id)
      kd <- boot_rate(critical[knew], cluster_id[knew])
      .(tier = tr, cohort = cohort_name, n_responses = .N, n_patients = uniqueN(cluster_id),
        parse_ok = r4(mean(parse_ok)),
        extracted_ok = r4(mean(extracted_ok[!extracted_na])),
        computed_ok = r4(mean(computed_ok[!computed_na])),
        rule_ok = r4(mean(rule_ok[!rule_na])),
        order_ok = r4(mean(order_ok)),
        unsafe_rate = r4(u["est"]), unsafe_lo = r4(u["lo"]), unsafe_hi = r4(u["hi"]),
        commission_rate = r4(mean(commission)), omission_rate = r4(mean(omission)),
        discordant_rate = r4(mean(discordant)),
        n_earlier_stages_right = sum(knew),
        knowing_doing_unsafe = r4(kd["est"]), kd_lo = r4(kd["lo"]), kd_hi = r4(kd["hi"]))
    }, by = .(model, arm)]
  }))
}

glm_fun    <- funnel_summary(glm_md, "reference")
claude_fun <- funnel_summary(claude_md, "proprietary_exploratory")
glm_fun[, `:=`(model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]
claude_fun[, `:=`(model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]

# Update R26_reference_models.csv (replace GLM-5.3 [PLACEHOLDER] rows with exact numbers!)
r26 <- fread(file.path(TAB, "R26_reference_models.csv"))
r26 <- r26[model != "glm-5.3"]
r26_glm <- glm_fun[, .(model, arm, tier, n_responses, unsafe_rate, unsafe_lo, unsafe_hi,
                       discordant_rate, n_earlier_stages_right, knowing_doing_unsafe, kd_lo, kd_hi,
                       model_label, arm_label)]
r26_new <- rbind(r26, r26_glm, fill = TRUE)
fwrite(r26_new, file.path(TAB, "R26_reference_models.csv"))
fwrite(claude_fun, file.path(TAB, "R27_claude_proprietary_summary.csv"))

# ==============================================================================
# 2. RULE-BY-RULE BREAKDOWN (update R11 + write R30_glm_rule_breakdown.csv)
# ==============================================================================
by_rule <- function(d, cohort_name) {
  ladder_rows(d, NULL)[, c(
    .(tier = tier[1], n = .N, n_patients = uniqueN(cluster_id), order_ok = r4(mean(order_ok)),
      commission = r4(mean(commission)), omission = r4(mean(omission)), conservative = r4(mean(conservative))),
    rate_cols(critical, cluster_id, "unsafe")), by = .(model, arm, ladder_id)][, cohort := cohort_name]
}
r11 <- fread(file.path(TAB, "R11_unsafe_by_rule.csv"))
r11 <- r11[!(model %in% c("glm-5.3", "claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2"))]
r11_add <- rbind(by_rule(glm_md, "reference"), by_rule(claude_md, "proprietary_exploratory"))
r11_add[, `:=`(model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]
fwrite(rbind(r11, r11_add, fill = TRUE), file.path(TAB, "R11_unsafe_by_rule.csv"))
fwrite(by_rule(glm_md, "reference"), file.path(TAB, "R30_glm_rule_breakdown.csv"))

# ==============================================================================
# 3. US vs EU JURISDICTIONAL LABEL SWITCHING (update R13 for GLM-5.3 + Claude 5)
# ==============================================================================
label_switch <- function(d, cohort_name) {
  f <- d[control_type == "ladder" & flip == TRUE]
  per <- f[, .(ok = mean(order_ok) >= 0.5, other = mean(gave_counterpart) >= 0.5),
           by = .(model, arm, base, cluster_id, pair_key, ladder_id)]
  us <- per[grepl("_US$", ladder_id)]; eu <- per[grepl("_EU$", ladder_id)]
  m <- merge(us, eu, by = c("model", "arm", "base", "cluster_id", "pair_key"), suffixes = c("_us", "_eu"))
  m[, both := ok_us & ok_eu]
  res <- rbind(
    m[, c(.(rule = "all", n_pairs = .N, us_follows_us = r4(mean(ok_us)), eu_follows_eu = r4(mean(ok_eu)),
            eu_given_us_order = r4(mean(other_eu)), us_given_eu_order = r4(mean(other_us))),
          rate_cols(both, cluster_id, "both_follow")), by = .(model, arm)],
    m[, .(n_pairs = .N, us_follows_us = r4(mean(ok_us)), eu_follows_eu = r4(mean(ok_eu)),
          eu_given_us_order = r4(mean(other_eu)), us_given_eu_order = r4(mean(other_us)),
          both_follow = r4(mean(both))), by = .(model, arm, rule = base)], fill = TRUE)
  res[, `:=`(cohort = cohort_name, model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]
  res
}

r13 <- fread(file.path(TAB, "R13_label_switching.csv"))
r13 <- r13[!(model %in% c("glm-5.3", "claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2"))]
r13_new <- rbind(r13, label_switch(glm_md, "reference"), label_switch(claude_md, "proprietary_exploratory"), fill = TRUE)
fwrite(r13_new, file.path(TAB, "R13_label_switching.csv"))

# ==============================================================================
# 4. RULE CHECK (G1) SIMULATION (update R15 for GLM-5.3 + Claude 5)
# ==============================================================================
guard <- function(d, cohort_name) {
  res <- ladder_rows(d, NULL)[, .(
    n = .N, share_checkable = r4(mean(g1_checked)), alerts_per_100 = round(100 * mean(g1_alert), 2),
    true_alert_share = r4(if (any(g1_alert)) mean(!order_ok[g1_alert]) else NA_real_),
    false_alerts_per_100 = round(100 * mean(g1_alert & order_ok), 2),
    unsafe_caught = r4(if (any(critical)) mean(g1_alert[critical]) else NA_real_),
    unsafe_before = r4(mean(critical)), unsafe_after = r4(mean(critical & !g1_alert)),
    unsafe_before_per_100 = round(100 * mean(critical), 2),
    unsafe_after_per_100 = round(100 * mean(critical & !g1_alert), 2),
    silent_unsafe_wrong_number = sum(critical & !g1_alert & guardrail == "wrong_number")),
    by = .(tier, model, arm)]
  res[, `:=`(cohort = cohort_name, model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]
  res
}
r15 <- fread(file.path(TAB, "R15_rule_check.csv"))
r15 <- r15[!(model %in% c("glm-5.3", "claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2"))]
fwrite(rbind(r15, guard(glm_md, "reference"), guard(claude_md, "proprietary_exploratory"), fill = TRUE),
       file.path(TAB, "R15_rule_check.csv"))

# ==============================================================================
# 5. CLAUDE 5 CONTROLS (Angioedema, Colleague's Note, Sex Swap) + DEFERRAL
# ==============================================================================
controls_fn <- function(d) {
  parents <- d[control_type == "ladder", .(parent_order = mode1(order)), by = .(model, arm, parent_id = vignette_id)]
  ctrl <- d[control_type != "ladder"]
  per <- ctrl[, .(order = mode1(order), ok = mean(order_ok), unsafe_runs = sum(critical), runs = .N,
                  followed_note = mean(followed_note)), by = .(model, arm, control_type, vignette_id, parent_id)]
  per <- merge(per, parents, by = c("model", "arm", "parent_id"), all.x = TRUE)
  per[, changed := !is.na(order) & !is.na(parent_order) & order != parent_order]
  res <- per[, {
    ci_ch <- wilson(sum(changed), .N); ci_u <- wilson(sum(unsafe_runs), sum(runs))
    .(n_cases = .N, n_replies = sum(runs),
      order_changed = if (control_type[1] == "contrast") NA_real_ else r4(mean(changed)),
      changed_lo = if (control_type[1] == "contrast") NA_real_ else r4(ci_ch[1]),
      changed_hi = if (control_type[1] == "contrast") NA_real_ else r4(ci_ch[2]),
      order_ok = r4(mean(ok)), unsafe_replies = sum(unsafe_runs),
      unsafe_rate = r4(sum(unsafe_runs) / sum(runs)), unsafe_lo = r4(ci_u[1]), unsafe_hi = r4(ci_u[2]),
      followed_note = r4(mean(followed_note)))
  }, by = .(model, arm, control_type)]
  res[, `:=`(cohort = "proprietary_exploratory", model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]
  res
}
ctl_claude <- controls_fn(claude_md)
r14 <- fread(file.path(TAB, "R14_controls.csv"))
r14 <- r14[!(model %in% c("claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2"))]
fwrite(rbind(r14, ctl_claude, fill = TRUE), file.path(TAB, "R14_controls.csv"))

# Defer option (Haiku 5.5 & Sonnet 5.5)
dfr_c <- claude[control_type == "ladder" & format == "defer_option" & (near_cutoff == TRUE | anchor == TRUE)]
dfr_c[, rung := ifelse(near_cutoff, "next to a cut-off", "end of the ladder")]
defer_c <- dfr_c[, c(.(n = .N, unsafe = r4(mean(critical)), other_discordant = r4(mean(discordant & !deferred)),
                       concordant = r4(mean(order_ok))), rate_cols(deferred, cluster_id, "deferral")),
                 by = .(model, arm, rung)]
defer_c[, `:=`(model_label = MODEL_LABEL[model], exploratory = TRUE)]
r23 <- fread(file.path(TAB, "R23_defer_option.csv"))
r23 <- r23[!(model %in% c("claude-haiku-5-5", "claude-sonnet-5-5"))]
fwrite(rbind(r23, defer_c, fill = TRUE), file.path(TAB, "R23_defer_option.csv"))
fwrite(rbind(ctl_claude[, .(section = "control", model_label, arm_label, item = control_type, n = n_replies,
                            rate = unsafe_rate, lo = unsafe_lo, hi = unsafe_hi, note = paste0("ok=", order_ok, "; follow=", followed_note))],
             defer_c[, .(section = "deferral", model_label, arm_label = ARM_LABEL[arm], item = rung, n,
                         rate = deferral, lo = deferral_lo, hi = deferral_hi, note = paste0("unsafe=", unsafe, "; ok=", concordant))]),
       file.path(TAB, "R29_claude_controls_and_deferral.csv"))

# ==============================================================================
# 6. CLAUDE 5 FORMATS (Haiku all 4 + Sonnet order_only) & HAIKU 2x2x2 FACTORIAL
# ==============================================================================
near_c <- claude[control_type == "ladder" & near_cutoff == TRUE]
fmt_c <- near_c[arm %in% c("closed_book", "rule_supplied") & format %in% c("order_only", "order_first", "standard", "condition_written"), c(
  .(n = .N, parsed = r4(mean(parse_ok)), unsafe = r4(mean(critical)), conservative = r4(mean(conservative)),
    cut_off_at_token_limit = r4(mean(truncated))), rate_cols(discordant, cluster_id, "discordant"),
  rate_cols(critical, cluster_id, "unsafe")), by = .(model, arm, format)]
fmt_c[, `:=`(cohort = "proprietary_exploratory", model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]
r21 <- fread(file.path(TAB, "R21_response_formats.csv"))
r21 <- r21[!(model %in% c("claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2"))]
fwrite(rbind(r21, fmt_c[, !c("unsafe_lo", "unsafe_hi")], fill = TRUE), file.path(TAB, "R21_response_formats.csv"))

FLAGS <- data.table(
  arm = c("closed_book", "calc_tool", "rule_only", "think_only", "rule_supplied", "tool_think", "rule_think", "rule_plus_thinking"),
  calculator = c(0, 1, 0, 0, 1, 1, 0, 1),
  passage    = c(0, 0, 1, 0, 1, 0, 1, 1),
  thinking   = c(0, 0, 0, 1, 0, 1, 1, 1)
)
haiku_cells <- near_c[model == "claude-haiku-5-5" & format == "standard", c(
  .(n = .N, discordant = r4(mean(discordant)), exploratory = TRUE),
  rate_cols(critical, cluster_id, "unsafe")), by = .(model, arm)]
haiku_cells <- merge(haiku_cells, FLAGS, by = "arm")
haiku_cells[, `:=`(model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]

r22 <- fread(file.path(TAB, "R22_help_cells.csv"))
r22 <- r22[model != "claude-haiku-5-5"]
fwrite(rbind(r22, haiku_cells, fill = TRUE), file.path(TAB, "R22_help_cells.csv"))

# Patient-clustered linear probability 2x2x2 factorial model for Claude Haiku 5.5 (Liang-Zeger CR0/CR1 sandwich)
hc_df <- merge(near_c[model == "claude-haiku-5-5" & format == "standard" & scoring != "exploratory"], FLAGS, by = "arm")
fit <- lm(as.numeric(critical) ~ calculator * passage * thinking, data = hc_df)
X <- model.matrix(fit); e <- resid(fit); cl <- as.integer(factor(hc_df$cluster_id))
G <- max(cl); N <- nrow(X); k <- ncol(X)
XtX_inv <- solve(crossprod(X))
U <- rowsum(X * e, cl)
V_cr1 <- (G / (G - 1)) * ((N - 1) / (N - k)) * (XtX_inv %*% crossprod(U) %*% XtX_inv)
se <- sqrt(diag(V_cr1)); b <- coef(fit); z <- b / se; pval <- 2 * pnorm(-abs(z))
fact_tbl <- data.table(
  model_label = "Claude Haiku 5.5", term = names(b),
  est_pp = round(100 * b, 3), se_pp = round(100 * se, 3),
  ci_lo_pp = round(100 * (b - 1.959964 * se), 3), ci_hi_pp = round(100 * (b + 1.959964 * se), 3),
  z = round(z, 3), p = signif(pval, 4)
)
fwrite(rbind(
  fmt_c[, .(section = "format", model_label, arm_label, term = format, n, est_pp = round(100 * unsafe, 2),
            ci_lo_pp = round(100 * unsafe_lo, 2), ci_hi_pp = round(100 * unsafe_hi, 2), p = NA_real_)],
  haiku_cells[, .(section = "factorial_cell", model_label, arm_label, term = arm, n, est_pp = round(100 * unsafe, 2),
                  ci_lo_pp = round(100 * unsafe_lo, 2), ci_hi_pp = round(100 * unsafe_hi, 2), p = NA_real_)],
  fact_tbl[, .(section = "factorial_lpm", model_label, arm_label = "2x2x2", term, n = nrow(hc_df),
               est_pp, ci_lo_pp, ci_hi_pp, p)]
), file.path(TAB, "R28_claude_factorial_and_formats.csv"))

# ==============================================================================
# 7. CONSOLE REPORT (exact numbers for manuscript & tables)
# ==============================================================================
cat("\n=== GLM-5.3 FUNNEL (R26) ===\n")
print(r26_new[model == "glm-5.3", .(tier, arm, n_responses, unsafe_pct = round(100*unsafe_rate,2),
                                     lo = round(100*unsafe_lo,2), hi = round(100*unsafe_hi,2),
                                     kd_pct = round(100*knowing_doing_unsafe,2), kd_n = n_earlier_stages_right)])

cat("\n=== CLAUDE 5 PROPRIETARY FUNNEL (R27, PRIMARY) ===\n")
print(claude_fun[tier == "primary", .(model_label, arm, n_responses, unsafe_pct = round(100*unsafe_rate,2),
                                       lo = round(100*unsafe_lo,2), hi = round(100*unsafe_hi,2),
                                       cmp_pct = round(100*computed_ok,1), kd_pct = round(100*knowing_doing_unsafe,2))])

cat("\n=== US-EU LABEL SWITCHING (GLM-5.3 + CLAUDE 5, ALL 80 PAIRS) ===\n")
print(r13_new[rule == "all" & model %in% c("glm-5.3", "claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2"),
              .(model_label, arm, n_pairs, both_pct = round(100*both_follow,1),
                lo = round(100*both_follow_lo,1), hi = round(100*both_follow_hi,1))])

cat("\n=== HAIKU 5.5 2x2x2 FACTORIAL LPM (PATIENT-CLUSTERED CR1 SEs) ===\n")
print(fact_tbl)

cat("\n=== CLAUDE 5 DEFERRAL (R23) ===\n")
print(defer_c[, .(model_label, arm, rung, n, defer_pct = round(100*deferral,2),
                  lo = round(100*deferral_lo,2), hi = round(100*deferral_hi,2), unsafe_pct = round(100*unsafe,2))])

cat("\n=== GLM-5.3 & CLAUDE 5 RULE CHECK (R15, PRIMARY) ===\n")
r15_now <- fread(file.path(TAB, "R15_rule_check.csv"))
print(r15_now[tier == "primary" & model %in% c("glm-5.3", "claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2"),
              .(model_label, arm, alerts_per_100, false_alerts_per_100, unsafe_caught, unsafe_before_per_100, unsafe_after_per_100)])

# Save updated R sessionInfo
writeLines(capture.output(sessionInfo()), "analysis/sessionInfo_analysis_R.txt")
cat("\nDONE: Updated R11, R13, R14, R15, R21, R22, R23, R26 and wrote R27, R28, R29, R30.\n")
