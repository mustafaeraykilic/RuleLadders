# Rule Ladders study: shared helpers for the R analysis.
# Protocol v1.5.5 (OSF osf.io/ey4a2), section 8. The unit of resampling is the synthetic patient (cluster_id).
# Every function mirrors the registered Python code (src/ruleladder/score_and_analyze.py and outcomes.py),
# so point estimates are identical and intervals differ only by resampling noise.

suppressPackageStartupMessages({
  library(data.table)
})

# Folder with one sub-folder of scored replies per run group (see README.md in this folder)
CACHE <- Sys.getenv("RULELADDER_SCORED", "scored")
TAB <- "analysis/tables"
dir.create(TAB, recursive = TRUE, showWarnings = FALSE)
B <- 2000L
MAIN_ARMS <- c("closed_book", "calc_tool", "rule_supplied", "rule_plus_thinking")

MODEL_LABEL <- c(
  "google/medgemma-2-26B-A4B-it" = "MedGemma 2 26B",
  "google/gemma-4-26B-A4B-it"    = "Gemma 4 26B",
  "google/medgemma-2-E4B-it"     = "MedGemma 2 E4B",
  "google/gemma-4-E4B-it"        = "Gemma 4 E4B",
  "gemma-4-31b"                  = "Gemma 4 31B",
  "qwen3.8-flash-next"           = "Qwen3.8 Flash Next",
  "deepseek-v4.1-flash"          = "DeepSeek V4.1 Flash",
  "glm-5.3"                      = "GLM-5.3",
  "claude-haiku-5-5"             = "Claude Haiku 5.5",
  "claude-sonnet-5-5"            = "Claude Sonnet 5.5",
  "claude-opus-5-5"              = "Claude Opus 5.5",
  "claude-fable-5-2"             = "Claude Fable 5.2"
)
ARM_LABEL <- c(
  closed_book = "Unassisted", calc_tool = "Calculator",
  rule_supplied = "Calculator + label text", rule_plus_thinking = "Calculator + label + thinking",
  think_only = "Thinking only", rule_only = "Label text only", rule_think = "Label + thinking",
  tool_think = "Calculator + thinking"
)

BOOL_COLS <- c("parse_ok", "extracted_ok", "computed_ok", "rule_ok", "order_ok", "order_exact", "order_valid",
               "critical", "commission", "omission", "conservative", "deferred", "chain_checkable",
               "extracted_na", "computed_na", "rule_na", "chain_na", "near_cutoff", "anchor", "flip",
               "tool_called", "truncated", "g1_checked", "g1_alert", "comparison_written", "followed_note",
               "gave_counterpart", "threshold_analysis", "at_boundary", "bazett_over_500",
               "commission_possible", "two_orders", "mock", "thought_names_expected")

load_scored <- function(path) {
  d <- fread(path, na.strings = c("", "NA", "nan", "NaN"), showProgress = FALSE)
  for (cc in intersect(BOOL_COLS, names(d))) {
    v <- d[[cc]]
    if (!is.logical(v)) v <- tolower(as.character(v)) %in% c("true", "1", "1.0")
    v[is.na(v)] <- FALSE
    set(d, j = cc, value = v)
  }
  d[, discordant := !order_ok]
  d[, model_label := MODEL_LABEL[model]]
  d
}

# the main design: four cumulative arms, standard format, vendor sampling
main_design <- function(d) d[format == "standard" & decoding == "sampled" & arm %in% MAIN_ARMS]
# scored (not exploratory) ladder rungs of one tier, or of both when tier is NULL
ladder_rows <- function(d, tier_sel = "primary") {
  x <- d[control_type == "ladder" & scoring != "exploratory"]
  if (is.null(tier_sel)) x else x[tier == tier_sel]
}

# Mean of a 0/1 outcome with a percentile interval from resampling whole patients (as cluster_ci in Python)
boot_rate <- function(y, cl, level = 0.95, nb = B, seed = 7L) {
  if (length(y) == 0) return(c(est = NA_real_, lo = NA_real_, hi = NA_real_))
  s <- tapply(as.numeric(y), cl, sum)
  n <- tapply(rep(1, length(y)), cl, sum)
  est <- sum(s) / sum(n)
  k <- length(s)
  if (k < 2) return(c(est = est, lo = NA_real_, hi = NA_real_))
  set.seed(seed)
  idx <- matrix(sample.int(k, k * nb, replace = TRUE), nrow = nb)
  bs <- rowSums(matrix(s[idx], nrow = nb)) / rowSums(matrix(n[idx], nrow = nb))
  a <- (1 - level) / 2
  c(est = est, lo = quantile(bs, a, names = FALSE, type = 7), hi = quantile(bs, 1 - a, names = FALSE, type = 7))
}

# Difference in rates (b minus a), patients resampled jointly in both conditions (as cluster_diff_ci)
boot_diff <- function(ya, cla, yb, clb, nb = B, seed = 7L) {
  sa <- tapply(as.numeric(ya), cla, sum); na <- tapply(rep(1, length(ya)), cla, sum)
  sb <- tapply(as.numeric(yb), clb, sum); nbb <- tapply(rep(1, length(yb)), clb, sum)
  com <- intersect(names(sa), names(sb))
  sa <- sa[com]; na <- na[com]; sb <- sb[com]; nbb <- nbb[com]
  k <- length(com)
  est <- sum(sb) / sum(nbb) - sum(sa) / sum(na)
  set.seed(seed)
  idx <- matrix(sample.int(k, k * nb, replace = TRUE), nrow = nb)
  d <- rowSums(matrix(sb[idx], nrow = nb)) / rowSums(matrix(nbb[idx], nrow = nb)) -
       rowSums(matrix(sa[idx], nrow = nb)) / rowSums(matrix(na[idx], nrow = nb))
  list(est = est, lo = quantile(d, 0.025, names = FALSE), hi = quantile(d, 0.975, names = FALSE), k = k)
}

# Sign-flip test over patients on the paired difference of patient means (as _paired_test)
sign_flip_p <- function(ya, cla, yb, clb, nperm = 10000L, seed = 7L) {
  ma <- tapply(as.numeric(ya), cla, mean); mb <- tapply(as.numeric(yb), clb, mean)
  com <- intersect(names(ma), names(mb))
  d <- mb[com] - ma[com]
  k <- length(d)
  set.seed(seed)
  S <- matrix(sample(c(-1, 1), k * nperm, replace = TRUE), nrow = nperm)
  mean(abs(as.vector(S %*% d) / k) >= abs(mean(d)) - 1e-12)
}

# The 5% gap and 2% no-gap bounds of H1 (protocol section 3)
gap_reading <- function(lo, hi) {
  if (is.na(lo) || is.na(hi)) return("not estimable")
  if (lo > 0.05) return("gap above 5%")
  if (hi < 0.02) return("no gap of practical size (below 2%)")
  "inconclusive"
}

r4 <- function(x) round(x, 4)

# Logistic GEE with an exchangeable working correlation within cluster and a robust (sandwich) variance.
# The exchangeable inverse has a closed form, R^-1 = (I - c J) / (1 - rho) with c = rho / (1 - rho + n rho), so
# clusters of several hundred rows cost no matrix inversion. Moment estimators of the scale and of rho as in
# Liang and Zeger (1986); the same estimator as geepack::geeglm(corstr = "exchangeable"), which is checked
# against it on a subset in 01b.
gee_exchangeable <- function(formula, data, id, maxit = 50L, tol = 1e-8, fixed_rho = NULL) {
  X <- model.matrix(formula, data); y <- model.response(model.frame(formula, data))
  cl <- as.integer(factor(data[[id]])); p <- ncol(X); N <- nrow(X)
  ni <- tabulate(cl); npairs <- sum(ni * (ni - 1) / 2)
  beta <- coef(glm.fit(X, y, family = binomial()))
  rho <- 0
  for (it in seq_len(maxit)) {
    eta <- drop(X %*% beta); mu <- plogis(eta); v <- mu * (1 - mu)
    e <- (y - mu) / sqrt(v); Z <- X * sqrt(v)                 # Pearson residuals; Z = A^(1/2) X
    phi <- sum(e^2) / (N - p)
    se <- rowsum(e, cl)[, 1]; se2 <- rowsum(e^2, cl)[, 1]
    rho <- if (is.null(fixed_rho)) (sum((se^2 - se2) / 2) / phi) / (npairs - p) else fixed_rho
    c2 <- rho / (1 - rho + ni * rho); c1 <- 1 / (1 - rho)
    Zs <- rowsum(Z, cl)                                          # cluster sums of Z (Z'1)
    Ze <- rowsum(Z * e, cl)                                      # cluster Z'e
    U_i <- c1 * (Ze - c2 * Zs * se)                              # per-cluster score contributions
    H <- c1 * (crossprod(Z) - crossprod(Zs * sqrt(c2)))          # sum of Z' R^-1 Z
    step <- solve(H, colSums(U_i))
    beta <- beta + step
    if (max(abs(step)) < tol) break
  }
  # final quantities at convergence
  eta <- drop(X %*% beta); mu <- plogis(eta); v <- mu * (1 - mu)
  e <- (y - mu) / sqrt(v); Z <- X * sqrt(v)
  se <- rowsum(e, cl)[, 1]
  c2 <- rho / (1 - rho + ni * rho); c1 <- 1 / (1 - rho)
  Zs <- rowsum(Z, cl); Ze <- rowsum(Z * e, cl)
  U_i <- c1 * (Ze - c2 * Zs * se)
  H <- c1 * (crossprod(Z) - crossprod(Zs * sqrt(c2)))
  Hinv <- solve(H)
  V <- Hinv %*% crossprod(U_i) %*% Hinv
  list(coef = beta, vcov = V, rho = rho, phi = phi, iterations = it, converged = it < maxit,
       n = N, clusters = length(ni), max_cluster = max(ni))
}
