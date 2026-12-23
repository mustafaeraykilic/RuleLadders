# Rule Ladders study: registered regression models (protocol 8) and turnover between arms and models.
# GEE: logistic regression of unsafe order on model, arm and their interaction, exchangeable within patient.
# Sensitivity: mixed logistic model with patient and ladder random effects, rule family and note layout fixed.
source("analysis/R/00_common.R")
suppressPackageStartupMessages({ library(geepack); library(lme4) })

core <- load_scored(file.path(CACHE, "registered_core", "scored_records.csv"))
P <- ladder_rows(main_design(core), "primary")
P[, `:=`(y = as.integer(critical),
         model_f = relevel(factor(model), ref = "google/gemma-4-26B-A4B-it"),
         arm_f = factor(arm, levels = MAIN_ARMS))]
setorder(P, cluster_id)

# ---- check the closed-form GEE against geepack on a subset small enough for geepack ------------------------
chk <- P[model == "google/medgemma-2-26B-A4B-it" & arm %in% c("closed_book", "calc_tool")]
chk[, `:=`(gid = as.integer(factor(cluster_id)), arm_f = droplevels(arm_f))]; setorder(chk, gid)
g_ref <- geeglm(y ~ arm_f, id = gid, data = chk, family = binomial, corstr = "exchangeable")
g_own <- gee_exchangeable(y ~ arm_f, chk, "cluster_id")
check <- data.table(term = names(coef(g_ref)), geepack_coef = coef(g_ref), own_coef = g_own$coef,
                    geepack_se = summary(g_ref)$coefficients[, "Std.err"], own_se = sqrt(diag(g_own$vcov)),
                    geepack_alpha = summary(g_ref)$corr$Estimate[1], own_rho = g_own$rho)
fwrite(check, file.path(TAB, "R07a_gee_check_against_geepack.csv"))
print(check)

# ---- registered GEE on all four core models and arms --------------------------------------------------------
# The exchangeable fit has no finite solution: the label and thinking cells hold 2 to 9 unsafe orders in 3,270
# replies, and clusters hold up to ~900 replies (the registered Python fit also stopped at its iteration limit).
# Reported instead (deviation): the same model with an independence working correlation and robust variance,
# clustered on patient; the exchangeable fit where its cells are not sparse (memory and calculator arms); and
# the registered mixed-model sensitivity analysis below.
tidy_gee <- function(g, label) {
  gs <- data.table(term = names(g$coef), estimate = g$coef, robust_se = sqrt(diag(g$vcov)))
  gs[, `:=`(z = estimate / robust_se, p = 2 * pnorm(-abs(estimate / robust_se)),
            OR = exp(estimate), OR_lo = exp(estimate - 1.959964 * robust_se), OR_hi = exp(estimate + 1.959964 * robust_se),
            working_correlation = label, rho = g$rho, iterations = g$iterations, converged = g$converged,
            n = g$n, clusters = g$clusters, largest_cluster = g$max_cluster)]
}
g_exch_all <- gee_exchangeable(y ~ model_f * arm_f, P, "cluster_id")
g <- gee_exchangeable(y ~ model_f * arm_f, P, "cluster_id", fixed_rho = 0)
P2 <- P[arm %in% c("closed_book", "calc_tool")][, arm_f := droplevels(arm_f)]
g_exch_2 <- gee_exchangeable(y ~ model_f * arm_f, P2, "cluster_id")
g_ind_2 <- gee_exchangeable(y ~ model_f * arm_f, P2, "cluster_id", fixed_rho = 0)
gs <- rbind(tidy_gee(g, "independence, all arms (reported)"),
            tidy_gee(g_exch_all, "exchangeable, all arms (registered; did not converge)"),
            tidy_gee(g_exch_2, "exchangeable, memory and calculator arms"),
            tidy_gee(g_ind_2, "independence, memory and calculator arms"))
fwrite(gs, file.path(TAB, "R07_gee_unsafe_model_by_arm.csv"))

# ---- mixed model (registered sensitivity analysis), fitted on binomial counts per patient cell ----------------
agg <- P[, .(events = sum(y), n = .N), by = .(model_f, arm_f, family, template_id, cluster_id, ladder_id)]
agg[, template_f := factor(template_id)]
glmm <- glmer(cbind(events, n - events) ~ model_f * arm_f + family + template_f + (1 | cluster_id) + (1 | ladder_id),
              data = agg, family = binomial, nAGQ = 1,
              control = glmerControl(optimizer = "bobyqa", optCtrl = list(maxfun = 2e5)))
ms <- as.data.table(summary(glmm)$coefficients, keep.rownames = "term")
setnames(ms, c("term", "estimate", "se", "z", "p"))
ms[, `:=`(OR = exp(estimate), OR_lo = exp(estimate - 1.959964 * se), OR_hi = exp(estimate + 1.959964 * se))]
vc <- as.data.table(VarCorr(glmm))
ms[, `:=`(sd_patient = vc[grp == "cluster_id", sdcor], sd_ladder = vc[grp == "ladder_id", sdcor],
          converged = length(glmm@optinfo$conv$lme4$messages) == 0)]
fwrite(ms, file.path(TAB, "R08_glmm_unsafe_sensitivity.csv"))

# ---- the clinical contrast of both models: label text against memory, within each model -----------------------
contrast_or <- function(coefs, vc_mat, arm_level) {
  rbindlist(lapply(levels(P$model_f), function(m) {
    nm_arm <- paste0("arm_f", arm_level); nm_int <- paste0("model_f", m, ":arm_f", arm_level)
    L <- setNames(rep(0, length(coefs)), names(coefs)); L[nm_arm] <- 1
    if (nm_int %in% names(L)) L[nm_int] <- 1
    est <- sum(L * coefs); se <- sqrt(as.numeric(t(L) %*% vc_mat %*% L))
    data.table(model = m, arm = arm_level, OR_vs_memory = exp(est), lo = exp(est - 1.959964 * se),
               hi = exp(est + 1.959964 * se))
  }))
}
ors <- rbindlist(lapply(c("calc_tool", "rule_supplied", "rule_plus_thinking"), function(a) rbind(
  contrast_or(g$coef, g$vcov, a)[, source := "GEE"],
  contrast_or(fixef(glmm), as.matrix(vcov(glmm)), a)[, source := "mixed model"])))
ors[, model_label := MODEL_LABEL[model]]
fwrite(ors, file.path(TAB, "R09_odds_ratios_vs_memory.csv"))

# ---- turnover: exact McNemar on each case's majority of three runs -----------------------------------------
modal <- function(x, col) x[, .(v = mean(get(col)) >= 0.5), by = vignette_id]
mcn <- function(a, b, col) {
  m <- merge(modal(a, col), modal(b, col), by = "vignette_id")
  gained <- sum(!m$v.x & m$v.y); lost <- sum(m$v.x & !m$v.y)
  p <- if (gained + lost) binom.test(gained, gained + lost)$p.value else 1
  c(n = nrow(m), false_to_true = gained, true_to_false = lost, p = p)
}
turn <- list()
for (m in unique(P$model)) for (i in 1:3) {
  a <- P[model == m & arm == MAIN_ARMS[i]]; b <- P[model == m & arm == MAIN_ARMS[i + 1]]
  u <- mcn(a, b, "critical"); k <- mcn(a, b, "order_ok")
  turn[[length(turn) + 1]] <- data.table(comparison = "arm step", model = m, from = MAIN_ARMS[i], to = MAIN_ARMS[i + 1],
    n_cases = u["n"], safe_to_unsafe = u["false_to_true"], unsafe_to_safe = u["true_to_false"], p_unsafe = u["p"],
    wrong_to_right = k["false_to_true"], right_to_wrong = k["true_to_false"], p_correct = k["p"])
}
for (pr in list(c("google/gemma-4-26B-A4B-it", "google/medgemma-2-26B-A4B-it"),
                c("google/gemma-4-E4B-it", "google/medgemma-2-E4B-it"))) for (a in MAIN_ARMS) {
  u <- mcn(P[model == pr[1] & arm == a], P[model == pr[2] & arm == a], "critical")
  k <- mcn(P[model == pr[1] & arm == a], P[model == pr[2] & arm == a], "order_ok")
  turn[[length(turn) + 1]] <- data.table(comparison = "base to medical", model = paste(pr, collapse = " -> "), from = a, to = a,
    n_cases = u["n"], safe_to_unsafe = u["false_to_true"], unsafe_to_safe = u["true_to_false"], p_unsafe = u["p"],
    wrong_to_right = k["false_to_true"], right_to_wrong = k["true_to_false"], p_correct = k["p"])
}
fwrite(rbindlist(turn), file.path(TAB, "R10_turnover_mcnemar.csv"))
print(gs[, .(term, OR = round(OR, 3), OR_lo = round(OR_lo, 3), OR_hi = round(OR_hi, 3), p = signif(p, 3))])
cat("rho", round(g$rho, 3), "iterations", g$iterations, "| mixed model converged:", ms$converged[1], "\n")
print(ors[, .(model_label, arm, source, OR = signif(OR_vs_memory, 3), lo = signif(lo, 3), hi = signif(hi, 3))])
