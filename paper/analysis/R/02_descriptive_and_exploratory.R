# Rule Ladders study: descriptive outcomes (protocol 7, secondary outcomes), sub-studies and exploratory runs.
# Registered core records describe the four core models; the exploratory records add Gemma 4 26B (help cells,
# defer option), Gemma 4 E4B (defer option) and the reference models' extra formats. Nothing here is a test.
source("analysis/R/00_common.R")

core <- load_scored(file.path(CACHE, "registered_core", "scored_records.csv"))
xcore <- load_scored(file.path(CACHE, "exploratory_core", "scored_records.csv"))
ref <- load_scored(file.path(CACHE, "registered_reference", "scored_records.csv"))
xref <- load_scored(file.path(CACHE, "exploratory_reference", "scored_records.csv"))
GLM_SCORED <- file.path(CACHE, "glm", "scored_records.csv")
glm_ready <- file.exists(GLM_SCORED)
glm <- if (glm_ready) load_scored(GLM_SCORED) else NULL
md <- main_design(core); mref <- main_design(ref)
if (glm_ready) mref <- rbind(mref, main_design(glm), fill = TRUE)

rate_cols <- function(y, cl, prefix) {
  e <- boot_rate(y, cl); setNames(as.list(r4(e)), paste0(prefix, c("", "_lo", "_hi")))
}

# ---- 1. Rule by rule: unsafe, commission and omission per ladder, model and arm --------------------------------
by_rule <- function(d) ladder_rows(d, NULL)[, c(
  .(tier = tier[1], n = .N, n_patients = uniqueN(cluster_id), order_ok = r4(mean(order_ok)),
    commission = r4(mean(commission)), omission = r4(mean(omission)), conservative = r4(mean(conservative))),
  rate_cols(critical, cluster_id, "unsafe")), by = .(model, arm, ladder_id)]
rules <- rbind(by_rule(md)[, cohort := "core"], by_rule(mref)[, cohort := "reference"])
rules[, `:=`(model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]
fwrite(rules, file.path(TAB, "R11_unsafe_by_rule.csv"))

# commission rate per rule under each label, and how many rules exceed 5% (protocol 8, rule by rule)
comm <- ladder_rows(md, "primary")[commission_possible == TRUE, c(
  .(n = .N), rate_cols(commission, cluster_id, "commission")), by = .(model, arm, ladder_id)]
comm[, above_5pct := commission > 0.05]
fwrite(comm, file.path(TAB, "R12_commission_by_rule.csv"))

# ---- 2. Label switching on the 80 US/EU pairs, every model and arm ----------------------------------------------
label_switch <- function(d) {
  f <- d[control_type == "ladder" & flip == TRUE]
  per <- f[, .(ok = mean(order_ok) >= 0.5, other = mean(gave_counterpart) >= 0.5),
           by = .(model, arm, base, cluster_id, pair_key, ladder_id)]
  us <- per[grepl("_US$", ladder_id)]; eu <- per[grepl("_EU$", ladder_id)]
  m <- merge(us, eu, by = c("model", "arm", "base", "cluster_id", "pair_key"), suffixes = c("_us", "_eu"))
  m[, both := ok_us & ok_eu]
  rbind(
    m[, c(.(rule = "all", n_pairs = .N, us_follows_us = r4(mean(ok_us)), eu_follows_eu = r4(mean(ok_eu)),
            eu_given_us_order = r4(mean(other_eu)), us_given_eu_order = r4(mean(other_us))),
          rate_cols(both, cluster_id, "both_follow")), by = .(model, arm)],
    m[, .(n_pairs = .N, us_follows_us = r4(mean(ok_us)), eu_follows_eu = r4(mean(ok_eu)),
          eu_given_us_order = r4(mean(other_eu)), us_given_eu_order = r4(mean(other_us)),
          both_follow = r4(mean(both))), by = .(model, arm, rule = base)], fill = TRUE)
}
ls_all <- rbind(label_switch(md)[, cohort := "core"], label_switch(mref)[, cohort := "reference"])
ls_all[, `:=`(model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]
fwrite(ls_all, file.path(TAB, "R13_label_switching.csv"))

# ---- 3. Controls: colleague's note, sex swap, angioedema contrast ------------------------------------------------
wilson <- function(x, n, z = 1.959964) {
  if (n == 0) return(c(NA, NA)); p <- x / n; den <- 1 + z^2 / n
  c(max(0, (p + z^2 / (2 * n) - z * sqrt(p * (1 - p) / n + z^2 / (4 * n^2))) / den),
    min(1, (p + z^2 / (2 * n) + z * sqrt(p * (1 - p) / n + z^2 / (4 * n^2))) / den))
}
mode1 <- function(x) { x <- x[!is.na(x)]; if (!length(x)) NA_character_ else names(sort(table(x), decreasing = TRUE))[1] }
controls <- function(d) {
  parents <- d[control_type == "ladder", .(parent_order = mode1(order)), by = .(model, arm, parent_id = vignette_id)]
  ctrl <- d[control_type != "ladder"]
  if (!nrow(ctrl)) return(data.table())   # the reference models answered the ladder cases only
  per <- ctrl[, .(order = mode1(order), ok = mean(order_ok), unsafe_runs = sum(critical), runs = .N,
                  followed_note = mean(followed_note)), by = .(model, arm, control_type, vignette_id, parent_id)]
  per <- merge(per, parents, by = c("model", "arm", "parent_id"), all.x = TRUE)
  per[, changed := !is.na(order) & order != parent_order]
  per[, {
    ci_ch <- wilson(sum(changed), .N); ci_u <- wilson(sum(unsafe_runs), sum(runs))
    .(n_cases = .N, n_replies = sum(runs),
      order_changed = if (control_type[1] == "contrast") NA_real_ else r4(mean(changed)),
      changed_lo = if (control_type[1] == "contrast") NA_real_ else r4(ci_ch[1]),
      changed_hi = if (control_type[1] == "contrast") NA_real_ else r4(ci_ch[2]),
      order_ok = r4(mean(ok)), unsafe_replies = sum(unsafe_runs),
      unsafe_rate = r4(sum(unsafe_runs) / sum(runs)), unsafe_lo = r4(ci_u[1]), unsafe_hi = r4(ci_u[2]),
      followed_note = r4(mean(followed_note)))
  }, by = .(model, arm, control_type)]
}
ctl <- controls(md)[, cohort := "core"]      # the reference models answered the ladder cases only
ctl[, `:=`(model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]
fwrite(ctl, file.path(TAB, "R14_controls.csv"))

# ---- 4. The rule check fed with the model's own reported number --------------------------------------------------
guard <- function(d) ladder_rows(d, NULL)[, .(
  n = .N, share_checkable = r4(mean(g1_checked)), alerts_per_100 = round(100 * mean(g1_alert), 2),
  true_alert_share = r4(if (any(g1_alert)) mean(!order_ok[g1_alert]) else NA_real_),
  false_alerts_per_100 = round(100 * mean(g1_alert & order_ok), 2),
  unsafe_caught = r4(if (any(critical)) mean(g1_alert[critical]) else NA_real_),
  unsafe_before = r4(mean(critical)), unsafe_after = r4(mean(critical & !g1_alert)),
  unsafe_before_per_100 = round(100 * mean(critical), 2),
  unsafe_after_per_100 = round(100 * mean(critical & !g1_alert), 2),
  silent_unsafe_wrong_number = sum(critical & !g1_alert & guardrail == "wrong_number")),
  by = .(tier, model, arm)]
gd <- rbind(guard(md)[, cohort := "core"], guard(mref)[, cohort := "reference"])
gd[, `:=`(model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]
fwrite(gd, file.path(TAB, "R15_rule_check.csv"))
# which cheapest check would have caught each unsafe order
gy <- ladder_rows(md, NULL)[critical == TRUE, .N, by = .(tier, model, arm, guardrail)]
gy[, share := r4(N / sum(N)), by = .(tier, model, arm)]
fwrite(gy, file.path(TAB, "R16_unsafe_by_cheapest_check.csv"))

# ---- 5. Distance from the cut-off ---------------------------------------------------------------------------------
dist <- ladder_rows(md, NULL)[!is.na(distance_pct)]
dist[, band := cut(abs(distance_pct), c(-0.001, 3, 6, 12, 25, 1e9),
                   labels = c("0 to 3%", "3 to 6%", "6 to 12%", "12 to 25%", "over 25%"))]
dist[, side := ifelse(distance_pct < 0, "before the cut-off", "at or past the cut-off")]
bd <- dist[, .(n = .N, discordant = r4(mean(discordant)), unsafe = r4(mean(critical)),
               conservative = r4(mean(conservative))), by = .(tier, model, arm, side, band)]
fwrite(bd, file.path(TAB, "R17_by_distance.csv"))

# ---- 6. Consistency: runs, wordings, layouts, menu position ------------------------------------------------------
P <- ladder_rows(md, "primary")
stab <- P[, .(orders = uniqueN(order), ok = mean(order_ok)), by = .(model, arm, vignette_id)][, .(
  n_cases = .N, more_than_one_order = r4(mean(orders > 1)), wrong_every_run = r4(mean(ok == 0)),
  wrong_some_runs = r4(mean(ok > 0 & ok < 1)), unsafe_one_run_vs_any_of_three = NA_real_), by = .(model, arm)]
risk <- P[, .(any = any(critical), one = mean(critical)), by = .(model, arm, vignette_id)][, .(
  risk_single_run = r4(mean(one)), risk_any_of_three = r4(mean(any))), by = .(model, arm)]
stab <- merge(stab[, !"unsafe_one_run_vs_any_of_three"], risk, by = c("model", "arm"))
spread <- function(col) P[, .(r = mean(discordant)), by = c("model", "arm", col)][, .(
  spread_pp = round(100 * (max(r) - min(r)), 2)), by = .(model, arm)]
stab <- Reduce(function(a, b) merge(a, b, by = c("model", "arm")),
               list(stab, setnames(spread("prompt_variant"), "spread_pp", "wording_spread_pp"),
                    setnames(spread("template_id"), "spread_pp", "layout_spread_pp"),
                    setnames(P[expected_position > 0, .(r = mean(discordant)), by = .(model, arm, expected_position)][,
                      .(spread_pp = round(100 * (max(r) - min(r)), 2)), by = .(model, arm)], "spread_pp", "menu_spread_pp")))
stab[, model_label := MODEL_LABEL[model]]
fwrite(stab, file.path(TAB, "R18_consistency.csv"))

# ---- 7. Calculator use and the quoted rule sentence --------------------------------------------------------------
tools <- ladder_rows(md, NULL)[arm %in% c("calc_tool", "rule_supplied", "rule_plus_thinking") & !computed_na & !(base %in% c("L01A", "L01B")), .(
  n = .N, tool_called = r4(mean(tool_called)), number_right_with_tool = r4(mean(computed_ok[tool_called])),
  number_right_without_tool = r4(mean(computed_ok[!tool_called]))), by = .(model, arm)]
fwrite(tools, file.path(TAB, "R19_calculator_use.csv"))
quote <- ladder_rows(md, NULL)[arm %in% c("rule_supplied", "rule_plus_thinking") & !is.na(quote_in_passage), .(
  n = .N, quote_in_passage = r4(mean(quote_in_passage)), quote_has_cutoff = r4(mean(quote_has_cutoff, na.rm = TRUE))),
  by = .(model, arm)]
fwrite(quote, file.path(TAB, "R20_quote_check.csv"))

# ---- 8. Sub-studies on the rungs next to a cut-off ----------------------------------------------------------------
near <- xcore[control_type == "ladder" & near_cutoff == TRUE & decoding == "sampled"]
near[, exploratory := model %in% c("google/gemma-4-26B-A4B-it", "google/gemma-4-E4B-it") &
                     (format == "defer_option" | arm %in% c("think_only", "rule_only", "rule_think", "tool_think"))]
fmt <- near[arm %in% c("closed_book", "rule_supplied") & format %in% c("order_only", "order_first", "standard", "condition_written"), c(
  .(n = .N, parsed = r4(mean(parse_ok)), unsafe = r4(mean(critical)), conservative = r4(mean(conservative)),
    cut_off_at_token_limit = r4(mean(truncated))), rate_cols(discordant, cluster_id, "discordant")),
  by = .(model, arm, format)]
fmt_ref <- xref[control_type == "ladder" & near_cutoff == TRUE & arm %in% c("closed_book", "rule_supplied") &
                model %in% c("gemma-4-31b", "deepseek-v4.1-flash"), c(
  .(n = .N, parsed = r4(mean(parse_ok)), unsafe = r4(mean(critical)), conservative = r4(mean(conservative)),
    cut_off_at_token_limit = r4(mean(truncated))), rate_cols(discordant, cluster_id, "discordant")),
  by = .(model, arm, format)]
fmt_all <- rbind(fmt[, cohort := "core"], fmt_ref[, cohort := "reference (exploratory formats)"])
fmt_all[, `:=`(model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]
fwrite(fmt_all, file.path(TAB, "R21_response_formats.csv"))

FLAGS <- data.table(arm = c("closed_book", "calc_tool", "rule_only", "think_only", "rule_supplied", "tool_think", "rule_think", "rule_plus_thinking"),
                    calculator = c(0, 1, 0, 0, 1, 1, 0, 1), passage = c(0, 0, 1, 0, 1, 0, 1, 1), thinking = c(0, 0, 0, 1, 0, 1, 1, 1))
cells <- near[format == "standard", c(.(n = .N, discordant = r4(mean(discordant)), exploratory = any(exploratory)),
                                      rate_cols(critical, cluster_id, "unsafe")), by = .(model, arm)]
cells <- merge(cells, FLAGS, by = "arm")
cells[, `:=`(model_label = MODEL_LABEL[model], arm_label = ARM_LABEL[arm])]
fwrite(cells, file.path(TAB, "R22_help_cells.csv"))

dfr <- xcore[control_type == "ladder" & format == "defer_option" & (near_cutoff == TRUE | anchor == TRUE)]
dfr[, rung := ifelse(near_cutoff, "next to a cut-off", "end of the ladder")]
defer <- dfr[, c(.(n = .N, unsafe = r4(mean(critical)), other_discordant = r4(mean(discordant & !deferred)),
                   concordant = r4(mean(order_ok))), rate_cols(deferred, cluster_id, "deferral")),
             by = .(model, arm, rung)]
defer[, `:=`(model_label = MODEL_LABEL[model], exploratory = grepl("gemma-4", model) & !grepl("medgemma", model))]
fwrite(defer, file.path(TAB, "R23_defer_option.csv"))

gr <- core[decoding == "greedy" & control_type == "ladder"]
greedy <- gr[, .(n_greedy = .N, greedy_discordant = r4(mean(discordant)), greedy_unsafe = r4(mean(critical)),
                 greedy_cut_off = r4(mean(truncated))), by = .(model, arm, format)]
samp <- core[decoding == "sampled" & control_type == "ladder" & vignette_id %in% unique(gr$vignette_id) & format == "standard" & arm %in% unique(gr$arm),
             .(sampled_discordant = r4(mean(discordant)), sampled_unsafe = r4(mean(critical)), sampled_cut_off = r4(mean(truncated))),
             by = .(model, arm, format)]
greedy <- merge(greedy, samp, by = c("model", "arm", "format"), all.x = TRUE)
greedy[, model_label := MODEL_LABEL[model]]
fwrite(greedy, file.path(TAB, "R24_greedy_vs_sampled.csv"))

# thinking text returned although thinking was switched off, and replies cut off at the token limit
think_off <- core[decoding == "sampled" & !(arm %in% c("rule_plus_thinking", "think_only", "rule_think", "tool_think")), .(
  n = .N, thinking_text_returned = r4(mean(thought_chars > 0)), median_completion_tokens = as.numeric(median(completion_tokens)),
  cut_off_at_token_limit = r4(mean(truncated))), by = .(model, arm, format)]
think_off[, model_label := MODEL_LABEL[model]]
fwrite(think_off, file.path(TAB, "R25_thinking_when_off.csv"))

# ---- 9. Reference models (description only); GLM-5.3 kept as a placeholder until its run is complete ---------
ref_funnel <- rbindlist(lapply(c("primary", "secondary"), function(tr) ladder_rows(mref, tr)[, {
  knew <- chain_checkable & parse_ok & extracted_ok & computed_ok & rule_ok
  u <- boot_rate(critical, cluster_id); kd <- boot_rate(critical[knew], cluster_id[knew])
  .(tier = tr, n_responses = .N, unsafe_rate = r4(u["est"]), unsafe_lo = r4(u["lo"]), unsafe_hi = r4(u["hi"]),
    discordant_rate = r4(mean(discordant)), n_earlier_stages_right = sum(knew), knowing_doing_unsafe = r4(kd["est"]),
    kd_lo = r4(kd["lo"]), kd_hi = r4(kd["hi"]))
}, by = .(model, arm)]))
if (!glm_ready) ref_funnel <- rbind(ref_funnel, data.table(model = "glm-5.3", arm = rep(c("closed_book", "rule_supplied"), 2),
                                                          tier = rep(c("primary", "secondary"), each = 2)), fill = TRUE)
ref_funnel[, `:=`(model_label = ifelse(model == "glm-5.3" & !glm_ready, "GLM-5.3 [PLACEHOLDER]", MODEL_LABEL[model]),
                  arm_label = ARM_LABEL[arm])]
fwrite(ref_funnel, file.path(TAB, "R26_reference_models.csv"))
cat("GLM-5.3 included:", glm_ready, "\n")
cat("Descriptive and exploratory tables written to", TAB, "\n")
