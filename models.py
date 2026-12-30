"""Extra models for Survey Studio. Every function returns lines, tables and warnings."""
import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.base.model import GenericLikelihoodModel


def design(data, xs):
    """Numbers stay as they are. Categories become 0/1 columns against the most common answer."""
    parts, notes = [], []
    for c in xs:
        if pd.api.types.is_numeric_dtype(data[c]):
            parts.append(data[[c]].astype(float).rename(columns={c: str(c).strip()}))
        else:
            s = data[c].astype(str)
            order = list(s.value_counts().index)
            notes.append(f"{str(c).strip()}: compared with '{order[0]}'")
            for level in order[1:]:
                parts.append((s == level).astype(float).rename(f"{str(c).strip()} = {level}").to_frame())
    if not parts:
        return pd.DataFrame(index=data.index), notes
    X = pd.concat(parts, axis=1)
    return X.loc[:, X.nunique() > 1], notes


def result(lines, tables, warnings=()):
    return {"lines": list(lines), "tables": [t.round(4) for t in tables], "warnings": list(warnings)}


def coef_table(names, coef, se, **extra):
    coef, se = np.asarray(coef, float), np.asarray(se, float)
    p = 2 * stats.norm.sf(np.abs(coef / se))
    return pd.DataFrame({"term": list(names), "coefficient": coef, "SE": se, "p-value": p, **extra})


def complete(df, columns, needed=20):
    data = df[list(dict.fromkeys(columns))].dropna()
    if len(data) < needed:
        raise ValueError(f"Only {len(data)} complete rows. At least {needed} are needed.")
    return data


def used(data, df):
    return f"Rows used: {len(data)} (left out because of missing answers: {len(df) - len(data)})"


def two_groups(df, y, group):
    data = complete(df, [y, group], 6)
    levels = list(data[group].unique())
    if len(levels) != 2:
        raise ValueError("The grouping question must have exactly two answers.")
    a, b = (data.loc[data[group] == v, y].astype(float) for v in levels)
    if min(len(a), len(b)) < 2:
        raise ValueError("Each group needs at least two rows.")
    table = pd.DataFrame({"group": [str(v) for v in levels], "n": [len(a), len(b)],
                          "mean": [a.mean(), b.mean()], "SD": [a.std(), b.std()],
                          "median": [a.median(), b.median()]})
    return result([used(data, df),
                   f"Welch t-test (compares means): p = {stats.ttest_ind(a, b, equal_var=False).pvalue:.4f}",
                   f"Mann-Whitney test (better for skewed numbers): p = {stats.mannwhitneyu(a, b).pvalue:.4f}"],
                  [table])


def correlation(df, columns, method):
    if len(columns) < 2:
        raise ValueError("Choose at least two number columns.")
    rows = []
    test = stats.pearsonr if method == "Pearson" else stats.spearmanr
    for i, a in enumerate(columns):
        for b in columns[i + 1:]:
            pair = df[[a, b]].dropna()
            if len(pair) < 4 or pair[a].nunique() < 2 or pair[b].nunique() < 2:
                continue
            r, p = test(pair[a], pair[b])
            rows.append({"first": str(a).strip(), "second": str(b).strip(), "n": len(pair),
                         "correlation": r, "p-value": p})
    if not rows:
        raise ValueError("Not enough data to correlate these columns.")
    return result([f"{method} correlation, using all rows available for each pair."], [pd.DataFrame(rows)])


def multinomial(df, y, xs, base):
    data = complete(df, [y] + xs, 30)
    levels = [base] + [v for v in data[y].value_counts().index if v != base]
    if base not in set(data[y]) or len(levels) < 3:
        raise ValueError("The outcome needs at least three answers, including the base answer.")
    X, notes = design(data, xs)
    code = data[y].map({v: i for i, v in enumerate(levels)})
    exog = sm.add_constant(X, has_constant="add")
    fit = sm.MNLogit(code, exog).fit(disp=False, maxiter=200)
    effects = fit.get_margeff(at="overall", dummy=True).margeff
    tables = []
    for j, level in enumerate(levels[1:]):
        t = coef_table(exog.columns, fit.params.iloc[:, j], fit.bse.iloc[:, j])
        t.insert(0, "answer", str(level))
        t["relative risk ratio"] = np.exp(t["coefficient"])
        t["marginal effect"] = [np.nan] + list(effects[:, j + 1])
        tables.append(t)
    warnings = []
    if data[y].value_counts().min() < 10 * X.shape[1]:
        warnings.append("Some answers are chosen by few people for this many variables. "
                        "Combine rare answers or use fewer X variables.")
    if not fit.mle_retvals["converged"] or np.nanmax(fit.bse.values) > 50:
        warnings.append("The model did not settle properly. Do not report it.")
    return result([used(data, df), f"Each answer is compared with '{base}'.",
                   f"Pseudo R squared = {fit.prsquared:.3f}", *notes], [pd.concat(tables)], warnings)


def count_model(df, y, xs):
    data = complete(df, [y] + xs, 30)
    target = data[y].astype(float)
    if (target < 0).any() or (target % 1 != 0).any():
        raise ValueError("A count outcome must be whole numbers, zero or above.")
    X, notes = design(data, xs)
    exog = sm.add_constant(X, has_constant="add")
    poisson = sm.GLM(target, exog, family=sm.families.Poisson()).fit()
    spread = poisson.pearson_chi2 / poisson.df_resid
    if spread > 1.5:
        fit = sm.NegativeBinomial(target, exog).fit(disp=False, maxiter=500, method="bfgs")
        names, coef, se = exog.columns, fit.params.iloc[:-1], fit.bse.iloc[:-1]
        chosen = f"Negative binomial used, because the counts vary more than Poisson allows (ratio {spread:.1f})."
        ok = fit.mle_retvals["converged"]
    else:
        fit = sm.GLM(target, exog, family=sm.families.Poisson()).fit(cov_type="HC1")
        names, coef, se = exog.columns, fit.params, fit.bse
        chosen = f"Poisson used with robust standard errors (spread ratio {spread:.1f})."
        ok = True
    table = coef_table(names, coef, se, **{"incidence rate ratio": np.exp(np.asarray(coef))})
    return result([used(data, df), chosen, *notes], [table],
                  [] if ok else ["The model did not settle properly. Do not report it."])


class _Tobit(GenericLikelihoodModel):
    def __init__(self, endog, exog, low, high, **kw):
        super().__init__(endog, exog, **kw)
        self.low, self.high = low, high

    def nloglikeobs(self, params):
        beta, sigma = params[:-1], np.exp(params[-1])
        y, mean = self.endog, self.exog @ beta
        ll = stats.norm.logpdf(y, mean, sigma)
        if self.low is not None:
            ll = np.where(y <= self.low, stats.norm.logcdf((self.low - mean) / sigma), ll)
        if self.high is not None:
            ll = np.where(y >= self.high, stats.norm.logsf((self.high - mean) / sigma), ll)
        return -ll


def tobit(df, y, xs, low=None, high=None):
    data = complete(df, [y] + xs, 30)
    target = data[y].astype(float).values
    X, notes = design(data, xs)
    at_low = int((target <= low).sum()) if low is not None else 0
    at_high = int((target >= high).sum()) if high is not None else 0
    if at_low + at_high == 0:
        raise ValueError("No values sit at your limit, so Tobit is not needed. Check the limit.")
    if len(data) - at_low - at_high < X.shape[1] + 10:
        raise ValueError("Too few values away from the limit.")
    # rescale so that large money values do not upset the search
    scale = target.std()
    centre, spread = X.mean(), X.std()
    Z = np.column_stack([np.ones(len(X)), ((X - centre) / spread).values])
    model = _Tobit(target / scale, Z, None if low is None else low / scale,
                   None if high is None else high / scale)
    start = np.append(np.linalg.lstsq(Z, target / scale, rcond=None)[0], 0.0)
    first = model.fit(start_params=start, method="bfgs", maxiter=1000, disp=False)
    fit = model.fit(start_params=first.params, method="newton", maxiter=100, disp=False)
    k = Z.shape[1]
    back = np.zeros((k, k))
    back[0, 0] = scale
    back[0, 1:] = -scale * centre.values / spread.values
    back[1:, 1:] = np.diag(scale / spread.values)
    coef = back @ fit.params[:k]
    se = np.sqrt(np.diag(back @ fit.cov_params()[:k, :k] @ back.T))
    sigma = np.exp(fit.params[-1]) * scale
    names = ["const", *X.columns]
    warnings = [] if np.isfinite(se).all() else ["Standard errors failed. Do not report this model."]
    return result([used(data, df), f"At the lower limit: {at_low}. At the upper limit: {at_high}.",
                   f"Sigma = {sigma:.4g}",
                   "Coefficients describe the underlying (uncensored) outcome.", *notes],
                  [coef_table(names, coef, se)], warnings)


def _two_step(outcome, X, chosen, Z):
    probit = sm.Probit(chosen, Z).fit(disp=False, maxiter=200)
    index = np.asarray(Z) @ np.asarray(probit.params)
    mills = stats.norm.pdf(index) / np.clip(stats.norm.cdf(index), 1e-10, None)
    keep = chosen == 1
    final = np.column_stack([X[keep], mills[keep]])
    return probit, np.linalg.lstsq(final, outcome[keep], rcond=None)[0]


def heckman(df, y, xs, selected, answer, zs, repeats=300):
    if not set(zs) - set(xs):
        raise ValueError("Add at least one selection variable that is NOT in the outcome equation. "
                         "It should affect who takes part but not the outcome itself.")
    data = df[list(dict.fromkeys([selected, *xs, *zs]))].dropna()
    chosen = (data[selected] == answer).astype(int)
    outcome = df.loc[data.index, y].astype(float)
    keep = (chosen == 0) | outcome.notna()
    data, chosen, outcome = data[keep], chosen[keep], outcome[keep].fillna(0)
    if chosen.sum() < 30 or (1 - chosen).sum() < 10:
        raise ValueError("Need at least 30 selected and 10 non-selected rows.")
    X, notes = design(data, xs)
    Z, more = design(data, zs)
    X = sm.add_constant(X, has_constant="add")
    Z = sm.add_constant(Z, has_constant="add")
    Xv, Zv, c, o = X.values, Z.values, chosen.values, outcome.values
    probit, beta = _two_step(o, Xv, c, Zv)
    rng, draws = np.random.default_rng(1), []
    for _ in range(repeats):
        i = rng.integers(0, len(c), len(c))
        try:
            draws.append(_two_step(o[i], Xv[i], c[i], Zv[i])[1])
        except Exception:
            continue
    se = np.std(draws, axis=0, ddof=1)
    outcome_table = coef_table([*X.columns, "inverse Mills ratio"], beta, se)
    selection_table = coef_table(Z.columns, probit.params, probit.bse)
    return result([f"Rows: {len(c)}, of which selected: {int(c.sum())}.",
                   "First table: outcome equation. Second table: selection (probit) equation.",
                   f"Standard errors of the outcome equation come from {len(draws)} bootstrap samples.",
                   "A significant inverse Mills ratio suggests selection bias.",
                   *dict.fromkeys(notes + more)], [outcome_table, selection_table])


def iv_2sls(df, y, endog, instruments, controls):
    if not instruments:
        raise ValueError("Choose at least one instrument.")
    data = complete(df, [y, endog, *instruments, *controls], 30)
    W, notes = design(data, controls)
    Zx, more = design(data, instruments)
    D, _ = design(data, [endog])
    if D.shape[1] != 1:
        raise ValueError("The problem variable must be a number or have exactly two answers.")
    W = sm.add_constant(W, has_constant="add")
    X = pd.concat([W, D], axis=1)
    Z = pd.concat([W, Zx], axis=1)
    target = data[y].astype(float).values
    first = sm.OLS(D.iloc[:, 0], Z).fit()
    robust_first = sm.OLS(D.iloc[:, 0], Z).fit(cov_type="HC1")
    restrict = np.eye(Z.shape[1])[W.shape[1]:]
    strength = float(np.squeeze(robust_first.f_test(restrict).fvalue))
    Xv, Zv = X.values, Z.values
    fitted = Zv @ np.linalg.lstsq(Zv, Xv, rcond=None)[0]
    bread = np.linalg.inv(fitted.T @ fitted)
    beta = bread @ fitted.T @ target
    error = target - Xv @ beta
    n, k = Xv.shape
    meat = (fitted * error[:, None] ** 2).T @ fitted
    se = np.sqrt(np.diag(bread @ meat @ bread) * n / (n - k))
    control = sm.OLS(target, X.assign(first_stage_error=first.resid)).fit(cov_type="HC1")
    lines = [used(data, df), f"Instrument strength, first-stage F = {strength:.2f}",
             f"Endogeneity test p = {control.pvalues['first_stage_error']:.4f} "
             "(small: ordinary regression is biased)"]
    extra = Zx.shape[1] - 1
    if extra > 0:
        check = sm.OLS(error, Z).fit()
        lines.append(f"Sargan over-identification test p = {stats.chi2.sf(n * check.rsquared, extra):.4f} "
                     "(small: at least one instrument looks invalid)")
    warnings = ["The app cannot prove your instrument is valid. Justify from theory why it affects "
                "the outcome only through the problem variable."]
    if strength < 10:
        warnings.insert(0, "Weak instrument (F below 10). Do not rely on these estimates.")
    first_table = coef_table(Z.columns, robust_first.params, robust_first.bse)
    return result([*lines, "First table: 2SLS with robust standard errors. Second: first stage.",
                   *dict.fromkeys(notes + more)], [coef_table(X.columns, beta, se), first_table], warnings)


def _match(y, treated, X, caliper=True):
    logit = sm.Logit(treated, X).fit(disp=False, maxiter=200)
    score = np.asarray(X) @ np.asarray(logit.params)
    t, c = np.where(treated == 1)[0], np.where(treated == 0)[0]
    distance = np.abs(score[t][:, None] - score[c][None, :])
    nearest = distance.argmin(axis=1)
    ok = distance[np.arange(len(t)), nearest] <= (0.2 * score.std() if caliper else np.inf)
    pairs_t, pairs_c = t[ok], c[nearest[ok]]
    return (y[pairs_t] - y[pairs_c]).mean(), pairs_t, pairs_c


def matching(df, y, treat, answer, xs, repeats=200):
    data = complete(df, [y, treat, *xs], 40)
    if data[treat].nunique() != 2:
        raise ValueError("The treatment question must have exactly two answers.")
    treated = (data[treat] == answer).astype(int).values
    if min(treated.sum(), (1 - treated).sum()) < 10:
        raise ValueError("Each group needs at least 10 rows.")
    X, notes = design(data, xs)
    exog = sm.add_constant(X, has_constant="add").values
    if y in X.columns:
        raise ValueError("The outcome cannot also be a matching variable.")
    outcome = data[y]
    if not pd.api.types.is_numeric_dtype(outcome):
        raise ValueError("The outcome must be a number (or combine it to 1 and 0 first).")
    o = outcome.astype(float).values
    effect, t, c = _match(o, treated, exog)
    if len(t) < 5:
        raise ValueError("Almost no comparable pairs were found. The groups are too different.")
    rng, draws = np.random.default_rng(1), []
    for _ in range(repeats):
        i = rng.integers(0, len(o), len(o))
        try:
            draws.append(_match(o[i], treated[i], exog[i])[0])
        except Exception:
            continue
    se = np.nanstd(draws, ddof=1)
    balance = []
    for j, name in enumerate(X.columns):
        v = X.iloc[:, j].values
        sd = np.sqrt((v[treated == 1].var(ddof=1) + v[treated == 0].var(ddof=1)) / 2)
        balance.append({"variable": name,
                        "standardised gap before": (v[treated == 1].mean() - v[treated == 0].mean()) / sd,
                        "standardised gap after": (v[t].mean() - v[c].mean()) / sd})
    balance = pd.DataFrame(balance)
    table = coef_table([f"effect of '{answer}' on those who have it (ATT)"], [effect], [se])
    warnings = ["Matching only adjusts for the variables you chose. Hidden differences can remain. "
                "The bootstrap standard error is approximate."]
    if (balance["standardised gap after"].abs() > 0.1).any():
        warnings.insert(0, "Groups are still unbalanced (gap above 0.1). Change the matching variables.")
    return result([used(data, df), f"Matched {len(t)} of {int(treated.sum())} treated rows to "
                   f"{len(set(c))} different comparison rows (nearest neighbour, caliper 0.2).", *notes],
                  [table, balance], warnings)


def panel(df, y, xs, entity, kind, time=None):
    columns = [y, entity, *xs] + ([time] if time else [])
    data = complete(df, columns, 30)
    size = data.groupby(entity)[entity].transform("size")
    data = data[size > 1]
    if data[entity].nunique() < 5:
        raise ValueError("Panel models need the same units observed more than once (at least 5 units).")
    if time and data.duplicated([entity, time]).any():
        raise ValueError("A unit appears twice in the same period. Check the ID and time columns.")
    X, notes = design(data, xs)
    if time:
        periods = pd.get_dummies(data[time].astype(str), prefix="period", drop_first=True, dtype=float)
        X = pd.concat([X, periods], axis=1)
    groups = pd.factorize(data[entity])[0]
    target = data[y].astype(float)
    n, units = len(data), groups.max() + 1
    cluster = {"cov_type": "cluster", "cov_kwds": {"groups": groups}}
    means_X = X.groupby(groups).transform("mean")
    means_y = target.groupby(groups).transform("mean")
    within_X, within_y = X - means_X, target - means_y
    changing = within_X.columns[within_X.abs().max() > 1e-9]
    if len(changing) == 0:
        raise ValueError("None of your X variables changes over time for any unit.")
    dropped = [c for c in X.columns if c not in changing]
    fe = sm.OLS(within_y, within_X[changing]).fit(**cluster)
    warnings = []
    if units < 30:
        warnings.append("Fewer than 30 units, so clustered standard errors may be too small.")
    lines = [f"Rows: {n}. Units: {units}. Periods per unit: {int(np.bincount(groups).min())} "
             f"to {int(np.bincount(groups).max())}.", "Standard errors are clustered by unit.", *notes]
    # Mundlak test: the robust version of the Hausman test
    # only variables whose unit averages differ (period dummies do not, in a balanced panel)
    varying = [c for c in changing if means_X[c].std() > 1e-9]
    helpers = means_X[varying].add_suffix(" (unit average)")
    mundlak = sm.OLS(target, sm.add_constant(pd.concat([X, helpers], axis=1), has_constant="add")).fit(**cluster)
    R = np.zeros((len(varying), len(mundlak.params)))
    for row, name in enumerate(helpers.columns):
        R[row, mundlak.params.index.get_loc(name)] = 1
    if varying:
        p = float(np.squeeze(mundlak.wald_test(R, use_f=False, scalar=True).pvalue))
        lines.append(f"Fixed versus random effects test (Mundlak) p = {p:.4f} "
                     "(small: prefer fixed effects)")
    if kind == "Fixed effects":
        table = coef_table(changing, fe.params, fe.bse)
        if dropped:
            warnings.append("Left out because they never change within a unit: " + ", ".join(dropped))
    else:
        # Swamy-Arora random effects
        k = len(changing)
        sigma_e = ((within_y - within_X[changing] @ fe.params) ** 2).sum() / (n - units - k)
        first = pd.DataFrame(X.values, columns=X.columns).groupby(groups).mean()
        first = first.loc[:, first.std() > 1e-9]
        between = sm.OLS(target.groupby(groups).mean().values,
                         sm.add_constant(first, has_constant="add")).fit()
        harmonic = units / np.sum(1 / np.bincount(groups))
        sigma_u = max(0, between.ssr / (units - len(between.params)) - sigma_e / harmonic)
        theta = 1 - np.sqrt(sigma_e / (sigma_e + np.bincount(groups)[groups] * sigma_u))
        exog = sm.add_constant(X, has_constant="add")
        means = exog.groupby(groups).transform("mean")
        re = sm.OLS(target - theta * means_y, exog - means.mul(theta, axis=0)).fit(**cluster)
        table = coef_table(re.params.index, re.params, re.bse)
    return result(lines, [table], warnings)
