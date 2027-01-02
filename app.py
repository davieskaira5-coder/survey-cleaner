import re
from difflib import SequenceMatcher
from io import BytesIO
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import plotly.express as px
import statsmodels.api as sm
import streamlit as st
from docx import Document
from docx.shared import Inches
from scipy import stats
from statsmodels.miscmodels.ordinal_model import OrderedModel
from statsmodels.stats.outliers_influence import variance_inflation_factor

import models
from models import design

st.set_page_config(page_title="Survey Studio", layout="wide",
                   page_icon=str(Path(__file__).with_name("icon.png")))
# bigger text and easy-to-tap controls, on computers and phones
st.markdown("""<style>
html { font-size: 18px; }
[data-testid="stCaptionContainer"] p { font-size: 0.95rem !important; }
[data-testid="stCheckbox"] label { padding: 0.4rem 0; align-items: center; }
[data-testid="stCheckbox"] label > span + div { transform: scale(1.4); margin-right: 0.6rem; }
[data-testid="stRadio"] label { padding: 0.3rem 0; }
.stButton button, .stDownloadButton button { min-height: 3rem; }
[role="tablist"] { flex-wrap: wrap; }
[role="tab"] { min-height: 3rem; }
@media (max-width: 640px) {
  h1 { font-size: 1.6rem !important; }
  [data-testid="stCheckbox"] label { padding: 0.55rem 0; }
  [data-testid="stCheckbox"] label > span + div { transform: scale(1.6); }
  div[data-baseweb="select"] > div { min-height: 3rem; }
  li[role="option"] { min-height: 3rem; }
}
</style>""", unsafe_allow_html=True)
logo, heading = st.columns([1, 12], vertical_alignment="center")
logo.image(str(Path(__file__).with_name("icon.png")), width=72)
heading.title("Survey Data Cleaning Studio: clean, explore, model")
st.caption("You choose each fix. Every change is recorded in a log. Your original file is never changed.")



# words that add little to a short variable name ("no" and "not" are kept on purpose)
FILLER = set("a an the of to in on at for and or is are was were do does did you your have has had "
             "how what which where when this that these please there any been being with from its it "
             "usually currently receive enough during because household if yes".split())
RESERVED = set("_all _b byte _coef _cons double float if in int long _n _pi _pred _rc _skip str strl using with".split())


def valid_name(name):
    """A name Stata accepts, and that this app will not mistake for a system column."""
    return (bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,31}", name))
            and name not in RESERVED and not name.startswith(META))


def name_problem(name, used):
    """Why a typed name cannot be used, in plain words. Empty text means it is fine."""
    if not name:
        return "it is empty"
    if len(name) > 32:
        return f"it has {len(name)} characters and the limit is 32"
    if not re.fullmatch(r"[A-Za-z0-9_]+", name):
        return "only letters, numbers, spaces and _ are allowed (no ? . / or brackets)"
    if name[0].isdigit():
        return "it starts with a number"
    if name.startswith(META):
        return "names starting with _, start or end are treated as system columns"
    if name in RESERVED:
        return "Stata keeps that word for itself"
    if name.lower() in used:
        return "another column already has that name"
    return ""


def key_words(text, most):
    """The few words that carry the meaning of a question."""
    text = re.sub(r"\([^)]*\)", " ", text.lower())  # drop notes in brackets
    text = re.sub(r"select (all|one)( that apply)?|^\s*if (yes|no|other|so)\b", " ", text)
    words = re.findall(r"[a-z0-9]+", text)
    kept = [w for w in words if w not in FILLER] or words or ["var"]
    short = kept[:most]
    short += [w for w in kept[most:] if w in ("no", "not")][:1]  # never lose a "not"
    return short


def short_names(columns):
    """Suggest a short, unique name for every column that is not already a good one."""
    columns = list(columns)
    taken, out = {str(c).lower() for c in columns if valid_name(str(c))}, {}
    headers = {str(c): c for c in columns}
    for c in columns:
        old = str(c)
        if valid_name(old) or old.startswith(META):
            continue
        # Kobo "select all that apply" columns look like: Question/Option
        question, slash, option = old.partition("/")
        if slash and question in headers:
            parent = out.get(headers[question], question)
            words = parent.split("_")[:2] + key_words(option, 2)
        else:
            words = key_words(old, 3)
        name = words[0]
        for word in words[1:]:
            if len(name) + len(word) + 1 > 32:
                break
            name += "_" + word
        if not valid_name(name[:32]):
            name = "q_" + name
        name = name[:32].rstrip("_")
        base, i = name, 2
        while name.lower() in taken:
            name = f"{base[:29]}_{i}"
            i += 1
        taken.add(name.lower())
        out[c] = name
    return out


def stata_labels(labels):
    lines = ["* Run this from the folder that holds cleaned_data.csv",
             'import delimited "cleaned_data.csv", clear case(preserve) varnames(1) bindquote(strict)']
    for name, question in labels.items():
        text = " ".join(question.split()).replace('"', "'").replace("`", "'").replace("$", "")
        lines.append(f'label variable {name} "{text[:80]}"')
    return "\n".join(lines) + "\n"


def show_questions(*columns):
    labels = st.session_state.get("var_labels", {})
    for c in columns:
        if c in labels:
            st.caption(f"{c} = {labels[c]}")


def footer():
    st.divider()
    st.caption("Built by Davies Deluxe Kaira, Agricultural Economics, LUANAR")


def small_p(table):
    """Show very small p-values as <0.001 instead of 0."""
    if "p-value" in table:
        table = table.copy()
        table["p-value"] = table["p-value"].map(
            lambda p: "" if pd.isna(p) else "<0.001" if p < 0.001 else f"{p:.4f}")
    return table


def small_p_text(line):
    return re.sub(r"(\bp(?:-value)?) = 0\.000\d", r"\1 < 0.001", line)


def load(file):
    name = file.name.lower()
    if name.endswith(".csv"):
        # sep=None also handles the semicolon CSVs that some tools export
        return pd.read_csv(file, sep=None, engine="python", encoding="utf-8-sig")
    if name.endswith(".xlsx"):
        return pd.read_excel(file)
    return pd.read_stata(file)


# columns the survey tool fills in itself: never edit their wording
META = ("_", "start", "end", "meta/", "formhub/", "interview__")


def text_columns(df):
    return [c for c in df.columns if df[c].map(lambda v: isinstance(v, str)).any()]


# common survey typos: wrong word -> right word. Add your own here.
TYPOS = {"convivence": "convenience", "cosumetics": "cosmetics", "handing": "handling",
         "occassionally": "occasionally", "signficantly": "significantly"}


def fix_words(text):
    for wrong, right in TYPOS.items():
        text = re.sub(rf"\b{wrong}\b",
                      lambda m: right.capitalize() if m.group()[0].isupper() else right,
                      text, flags=re.IGNORECASE)
    return text


def spelling_suggestions(df):
    rows = []
    for c in text_columns(df):
        for old, n in df[c].dropna().value_counts().items():
            if isinstance(old, str):
                new = fix_words(" ".join(old.split()))
                if new != " ".join(old.split()):
                    rows.append({"apply": False, "column": c, "found": " ".join(old.split()),
                                 "change to": new, "cells": int(n)})
    return pd.DataFrame(rows)


def clean(df, trim, empty, case, dupes):
    df, log = df.copy(), []
    if trim:
        for c in text_columns(df):
            # also squeezes double spaces inside an answer
            tidy = lambda v: (" ".join(v.split()) or None) if isinstance(v, str) else v
            n = int(df[c].map(lambda v: isinstance(v, str) and tidy(v) != v).sum())
            if n:
                df[c] = df[c].map(tidy).infer_objects()
                log.append(f"{c}: trimmed spaces or blanked empty text in {n} cells")
    if empty:
        rows, cols = len(df), list(df.columns)
        df = df.dropna(how="all").dropna(axis=1, how="all")
        if rows - len(df):
            log.append(f"Removed {rows - len(df)} empty rows")
        gone = [str(c) if len(str(c)) <= 35 else str(c)[:32] + "..." for c in cols if c not in df.columns]
        if gone:
            log.append("Removed empty columns: " + ", ".join(gone))
    if case:
        for c in text_columns(df):
            if str(c).startswith(META):
                continue
            s = df[c].dropna()
            s = s[s.map(lambda v: isinstance(v, str))]
            # only for category-like columns, not names or open answers
            if s.str.lower().nunique() > 20 or s.str.lower().nunique() == len(s):
                continue
            best = s.groupby(s.str.lower()).agg(lambda g: g.value_counts().index[0])
            # one spelling per answer, always starting with a capital letter
            best = {k: v[:1].upper() + v[1:] for k, v in best.items()}
            new = df[c].map(lambda v: best.get(v.lower(), v) if isinstance(v, str) else v)
            changed = df[c].notna() & (df[c] != new)
            if changed.any():
                pairs = sorted({f"'{a}' to '{b}'" for a, b in zip(df.loc[changed, c], new[changed])})
                log.append(f"{c}: {int(changed.sum())} cells changed ({', '.join(pairs)})")
                df[c] = new
    if dupes:
        answers = [c for c in df.columns if not str(c).startswith(META)]
        repeat = df.duplicated(subset=answers or None)
        if repeat.any():
            lines = ", ".join(str(i + 2) for i in df.index[repeat])
            log.append(f"Removed {int(repeat.sum())} repeated records (file rows {lines})")
            df = df[~repeat]
    return df, log


def is_id(name):
    """farmer_id, id, hhid, ID number: labels, not quantities, so 99 is not a missing code there."""
    return bool(re.search(r"(^|[_ ])id($|[_ ])|hhid$", str(name).strip(), flags=re.IGNORECASE))


def audit(df):
    rows = []
    for c in df.columns:
        s = df[c]
        outliers = codes = 0
        if not is_id(c) and pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            codes = int(s.isin([-99, -98, -88, 99, 999, 9999]).sum())
            q1, q3 = s.quantile(0.25), s.quantile(0.75)
            gap = 1.5 * (q3 - q1)
            if gap > 0:
                outliers = int(((s < q1 - gap) | (s > q3 + gap)).sum())
        rows.append({"column": str(c), "missing": int(s.isna().sum()),
                     "possible outliers": outliers, "possible missing codes": codes})
    return pd.DataFrame(rows)


CODES = [-99, -98, -88, 99, 999, 9999]
LIKERT = ["strongly disagree", "disagree", "neutral", "agree", "strongly agree"]


def similar_suggestions(df):
    """Near-identical answers such as Lilongwee / Lilongwe. Suggestions only."""
    rows = []
    for c in text_columns(df):
        if str(c).startswith(META):
            continue
        counts = df[c].dropna().astype(str).value_counts()
        if len(counts) > 30:
            continue
        # most common first; known typos are handled by spelling_suggestions
        values = [v for v in counts.index if fix_words(v) == v]
        for i, common in enumerate(values):
            for rare in values[i + 1:]:
                a, b = common.lower().split(), rare.lower().split()
                if len(a) != len(b) or any(ch.isdigit() for ch in common + rare):
                    continue
                diff = [(x, y) for x, y in zip(a, b) if x != y]
                if len(diff) != 1:
                    continue
                x, y = diff[0]
                # agree/disagree, male/female, able/unable are opposites, not typos
                if x.endswith(y) or y.endswith(x) or min(len(x), len(y)) < 5:
                    continue
                if SequenceMatcher(None, x, y).ratio() >= 0.85:
                    rows.append({"apply": False, "column": c, "found": rare,
                                 "change to": common, "cells": int(counts[rare])})
    return pd.DataFrame(rows)


def numeric_columns(df):
    return [c for c in df.columns if not str(c).startswith(META)
            and pd.api.types.is_numeric_dtype(df[c])
            and not pd.api.types.is_bool_dtype(df[c]) and df[c].notna().any()]


def category_columns(df, most=30):
    return [c for c in df.columns if not str(c).startswith(META)
            and c not in numeric_columns(df) and 2 <= df[c].nunique() <= most]


def apply_rules(df, rules):
    df, log = df.copy(), []
    for r in rules:
        c = r["column"]
        if c not in df.columns:
            continue
        s = df[c]
        if r["action"] == "combine":
            hit = s.isin(r["answers"])
            if hit.any():
                df[c] = s.mask(hit, r["name"])
                log.append(f"{c}: {int(hit.sum())} cells combined "
                           f"({' + '.join(r['answers'])} -> '{r['name']}')")
            continue
        if r["action"] == "codes":
            hit = s.isin(r["codes"])
            if hit.any():
                df[c] = s.mask(hit)
                log.append(f"{c}: {int(hit.sum())} missing codes {r['codes']} set to missing")
            continue
        low, high = r["low"], r["high"]
        hit = (s < low) | (s > high)
        if not hit.any():
            continue
        if r["action"] == "missing":
            df[c] = s.mask(hit)
            what = "set to missing"
        else:
            df[c] = s.clip(low, high)
            what = "capped to the limit"
        log.append(f"{c}: {int(hit.sum())} values outside {low:g} to {high:g} {what}")
    return df, log


def describe(df):
    rows = []
    for c in numeric_columns(df):
        s = df[c].dropna()
        rows.append({"variable": str(c), "n": len(s), "missing": int(df[c].isna().sum()),
                     "mean": s.mean(), "SD": s.std(), "median": s.median(),
                     "IQR": s.quantile(0.75) - s.quantile(0.25), "min": s.min(), "max": s.max()})
    return pd.DataFrame(rows).round(2)


def frequencies(df, c):
    t = df[c].fillna("(missing)").astype(str).value_counts().rename_axis("answer").reset_index(name="count")
    t["percent"] = (100 * t["count"] / t["count"].sum()).round(1)
    return t


def fit_model(df, y, xs, kind, event=None, order=None, use_log=False):
    data = df[[y] + xs].dropna()
    if kind == "ordered":
        data = data[data[y].isin(order)]
    X, notes = design(data, xs)
    out = {"n": len(data), "dropped": len(df) - len(data), "notes": notes, "warnings": []}
    if X.shape[1] == 0 or len(data) <= X.shape[1] + 5:
        raise ValueError("Too few complete rows for these variables. Choose fewer X variables.")
    exog = sm.add_constant(X, has_constant="add")

    if kind == "ols":
        target = data[y].astype(float)
        if use_log:
            target = np.log(target)
        fit = sm.OLS(target, exog).fit(cov_type="HC1")
        table = pd.DataFrame({"coefficient": fit.params, "robust SE": fit.bse, "p-value": fit.pvalues})
        out["measures"] = f"R squared = {fit.rsquared:.3f}, adjusted = {fit.rsquared_adj:.3f}"
        room = len(data) / X.shape[1]
    elif kind in ("logit", "probit"):
        target = (data[y] == event).astype(int)
        if target.nunique() < 2:
            raise ValueError("The outcome has only one answer among the complete rows.")
        model = sm.Logit if kind == "logit" else sm.Probit
        fit = model(target, exog).fit(disp=False, maxiter=200)
        table = pd.DataFrame({"coefficient": fit.params, "SE": fit.bse, "p-value": fit.pvalues})
        if kind == "logit":
            table["odds ratio"] = np.exp(fit.params)
        effects = fit.get_margeff(at="overall", dummy=True)
        table["marginal effect (dy/dx)"] = pd.Series(effects.margeff, index=X.columns)
        out["measures"] = f"Pseudo R squared = {fit.prsquared:.3f}"
        room = min(target.sum(), len(target) - target.sum()) / X.shape[1]
        if not fit.mle_retvals["converged"] or fit.bse.max() > 50:
            out["warnings"].append("The model did not settle properly. Do not report it. "
                                   "Use fewer X variables or combine rare answers.")
    else:
        target = pd.Series(pd.Categorical(data[y], categories=order, ordered=True), index=data.index)
        target = target.cat.remove_unused_categories()
        fit = OrderedModel(target, X, distr="logit").fit(method="bfgs", disp=False, maxiter=1000)
        table = pd.DataFrame({"coefficient": fit.params, "SE": fit.bse, "p-value": fit.pvalues}).iloc[:X.shape[1]]
        table["odds ratio"] = np.exp(table["coefficient"])
        out["measures"] = "Order used: " + " < ".join(map(str, target.cat.categories))
        room = len(data) / X.shape[1]
        if not fit.mle_retvals["converged"]:
            out["warnings"].append("The model did not settle properly. Do not report it.")

    if room < 10:
        out["warnings"].append("Small sample for this many variables. Results may be unstable.")
    if X.shape[1] > 1:
        values = sm.add_constant(X, has_constant="add").values
        vif = pd.DataFrame({"variable": X.columns,
                            "VIF": [variance_inflation_factor(values, i + 1) for i in range(X.shape[1])]})
        out["vif"] = vif.round(2)
        if vif["VIF"].max() > 10:
            out["warnings"].append("Some X variables overlap strongly (VIF above 10).")
    out["table"] = table.round(4).rename_axis("term").reset_index()
    return out


def compare_groups(df, y, x):
    data = df[[y, x]].dropna()
    if y in numeric_columns(df):
        groups = [g[y].values for _, g in data.groupby(x) if len(g) > 1]
        if len(groups) < 2 or data[y].nunique() < 2:
            return None
        return (f"ANOVA p-value = {stats.f_oneway(*groups).pvalue:.4f}. "
                f"Kruskal-Wallis p-value = {stats.kruskal(*groups).pvalue:.4f} "
                "(prefer Kruskal-Wallis when the numbers are very skewed).")
    table = pd.crosstab(data[y], data[x])
    if min(table.shape) < 2:
        return None
    result = stats.chi2_contingency(table)
    text = f"Chi-square p-value = {result.pvalue:.4f}."
    if (result.expected_freq < 5).mean() > 0.2:
        text += " Many groups are very small, so treat this with caution."
    return text


def word_report(items, log):
    """items: list of {title, lines, tables, chart}. chart is a frequency table or None."""
    doc = Document()
    doc.add_heading("Survey results", 0)
    for item in items:
        doc.add_heading(item["title"], 1)
        for line in item["lines"]:
            doc.add_paragraph(line)
        for table in item["tables"]:
            grid = doc.add_table(rows=1, cols=len(table.columns), style="Light Grid Accent 1")
            for cell, name in zip(grid.rows[0].cells, table.columns):
                cell.text = str(name)
            for row in table.itertuples(index=False):
                for cell, value in zip(grid.add_row().cells, row):
                    cell.text = "" if pd.isna(value) else str(value)
            doc.add_paragraph()
        t = item["chart"]
        if t is not None:
            fig, ax = plt.subplots(figsize=(7, 0.45 * len(t) + 1))
            bars = ax.barh(range(len(t)), t["count"], color="#0868c9")
            ax.set_yticks(range(len(t)), [str(a) for a in t["answer"]])
            ax.invert_yaxis()
            ax.bar_label(bars, labels=[f"{p}%" for p in t["percent"]], padding=3)
            ax.margins(x=0.12)
            ax.set_xlabel("Number of respondents")
            ax.spines[["top", "right"]].set_visible(False)
            picture = BytesIO()
            fig.savefig(picture, format="png", dpi=200, bbox_inches="tight")
            plt.close(fig)
            doc.add_picture(picture, width=Inches(6))
    if log:
        doc.add_heading("Changes made to the data", 1)
        for line in log:
            doc.add_paragraph(line, style="List Bullet")
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


def add_to_report(item):
    items = st.session_state["report"]
    items[:] = [i for i in items if i["title"] != item["title"]] + [item]


def extra_models(df, method, changes):
    numbers = numeric_columns(df)
    two = [c for c in df.columns if not str(c).startswith(META) and df[c].nunique() == 2]
    usable = numbers + category_columns(df, 15)
    everything = list(df.columns)

    def one(label, options, key=None):
        if not options:
            st.info(f"No suitable column for: {label}")
            return None
        value = st.selectbox(label, options, key=f"{method}|{key or label}")
        show_questions(value)
        return value

    def many(label, taken=()):
        values = st.multiselect(label, [c for c in usable if c not in taken], key=f"{method}|{label}")
        show_questions(*values)
        return values

    call, title = None, method
    if method == "Two-group tests":
        y, g = one("Number to compare", numbers), one("Two groups", two)
        if y is not None and g is not None:
            title = f"{str(y).strip()} by {str(g).strip()}"
            call = lambda: models.two_groups(df, y, g)
    elif method == "Correlation":
        cols = st.multiselect("Number columns", numbers, key=f"{method}|cols")
        show_questions(*cols)
        kind = st.radio("Type", ["Pearson", "Spearman"], horizontal=True, key=f"{method}|type")
        call = lambda: models.correlation(df, cols, kind)
    elif method == "Multinomial logit":
        y = one("Outcome with 3 or more answers", [c for c in category_columns(df, 8) if df[c].nunique() > 2])
        if y is not None:
            base = one("Compare the other answers with", list(df[y].value_counts().index), f"base{y}")
            xs = many("Explanatory variables", [y])
            title = f"Multinomial logit: {str(y).strip()}"
            call = lambda: models.multinomial(df, y, xs, base)
    elif method.startswith("Count"):
        y = one("Count outcome (whole numbers)", numbers)
        if y is not None:
            xs = many("Explanatory variables", [y])
            title = f"Count model: {str(y).strip()}"
            call = lambda: models.count_model(df, y, xs)
    elif method == "Tobit":
        y = one("Outcome", numbers)
        if y is not None:
            xs = many("Explanatory variables", [y])
            low = high = None
            if st.checkbox("Values pile up at a lowest limit", value=True, key=f"{method}|haslow"):
                low = st.number_input("Lower limit", value=0.0, key=f"{method}|low")
            if st.checkbox("Values pile up at a highest limit", key=f"{method}|hashigh"):
                high = st.number_input("Upper limit", value=float(df[y].max()), key=f"{method}|high")
            title = f"Tobit: {str(y).strip()}"
            call = lambda: models.tobit(df, y, xs, low, high)
    elif method == "Heckman selection":
        y = one("Outcome (seen only for selected people)", numbers)
        chosen = one("Question that shows who is selected", two)
        if y is not None and chosen is not None:
            answer = one("Answer that means selected", list(df[chosen].dropna().unique()), f"a{chosen}")
            xs = many("Outcome equation: explanatory variables", [y, chosen])
            zs = many("Selection equation: variables (include at least one extra)", [y, chosen])
            title = f"Heckman: {str(y).strip()}"
            call = lambda: models.heckman(df, y, xs, chosen, answer, zs)
    elif method.startswith("Instrumental"):
        y = one("Outcome", numbers)
        d = one("Problem (endogenous) variable", [c for c in dict.fromkeys(numbers + two) if c != y])
        if y is not None and d is not None:
            z = many("Instruments", [y, d])
            w = many("Other control variables", [y, d, *z])
            title = f"2SLS: {str(y).strip()}"
            call = lambda: models.iv_2sls(df, y, d, z, w)
    elif method.startswith("Propensity"):
        treat = one("Treatment question (two answers)", two)
        if treat is not None:
            answer = one("Answer that means treated", list(df[treat].dropna().unique()), f"a{treat}")
            y = one("Outcome (a number)", [c for c in numbers if c != treat])
            if y is not None:
                xs = many("Variables to match on (measured before treatment)", [y, treat])
                title = f"Matching: effect of {str(treat).strip()} on {str(y).strip()}"
                call = lambda: models.matching(df, y, treat, answer, xs)
    else:
        unit = one("ID of the unit (household, firm, person)", everything)
        period = one("Time period column", ["(none)"] + everything)
        y = one("Outcome", [c for c in numbers if c not in (unit, period)])
        if y is not None:
            xs = many("Explanatory variables", [y, unit, period])
            kind = st.radio("Type", ["Fixed effects", "Random effects"], horizontal=True, key=f"{method}|type")
            title = f"{kind}: {str(y).strip()}"
            call = lambda: models.panel(df, y, xs, unit, kind, None if period == "(none)" else period)
    if call is None:
        return

    chosen_now = tuple((k, str(v)) for k, v in sorted(st.session_state.items()) if str(k).startswith(method + "|"))
    settings = (method, title, chosen_now, changes)
    if st.button("Run", key="run_extra"):
        try:
            with st.spinner("Estimating..."):
                found = call()
                found["tables"] = [small_p(t) for t in found["tables"]]
                found["lines"] = [small_p_text(line) for line in found["lines"]]
                st.session_state["extra"] = (settings, found)
        except Exception as error:
            st.session_state["extra"] = None
            st.error(f"Could not run this: {error}")
    saved = st.session_state.get("extra")
    if saved and saved[0] == settings:
        out = saved[1]
        for warning in out["warnings"]:
            st.warning(warning)
        for line in out["lines"]:
            st.write(line)
        for table in out["tables"]:
            st.dataframe(table, hide_index=True)
        if st.button("Add this result to report", key="add_extra"):
            add_to_report({"title": title, "lines": out["lines"] + out["warnings"],
                           "tables": out["tables"], "chart": None})


guide = Path(__file__).with_name("guide.md")
if guide.exists():
    with st.expander("New here? How to use this app"):
        st.markdown(guide.read_text(encoding="utf-8"))

file = st.file_uploader("Upload survey data", type=["csv", "xlsx", "dta"])

# 1-click button to load your built-in practice dataset
if st.button("📂 Load Practice Survey Data (Demo)"):
    st.session_state["use_demo"] = True

if file is not None:
    st.session_state["use_demo"] = False

if file is None and not st.session_state.get("use_demo"):
    st.info("Upload a file above, or click 'Load Practice Survey Data' to test the app immediately.")
    footer()
    st.stop()

try:
    if file is not None:
        raw = load(file)
        current_id = (file.name, len(raw))
    else:
        demo_path = Path(__file__).with_name("practice_farmers.csv")
        raw = pd.read_csv(demo_path)
        current_id = ("practice_farmers.csv", len(raw))
except Exception as error:
    st.error(f"Could not read this file: {error}")
    st.stop()

if st.session_state.get("file_id") != current_id:
    # a new file starts fresh: forget ticks, settings and results from the last one
    for key in list(st.session_state):
        if key != "use_demo":
            del st.session_state[key]
    st.session_state["file_id"] = current_id
    st.session_state["rules"] = []
    st.session_state["model"] = None
    st.session_state["report"] = []
st.session_state.setdefault("report", [])
rules = st.session_state["rules"]

tab_clean, tab_review, tab_explore, tab_model, tab_report = st.tabs(
    ["1. Clean", "2. Review and combine", "3. Explore", "4. Model", "5. Report"])

with tab_clean:
    st.write(f"{len(raw)} rows, {raw.shape[1]} columns")
    st.dataframe(raw.head(20))
    st.subheader("Problems to check")
    st.dataframe(audit(raw), hide_index=True)

    st.subheader("Choose your fixes")
    trim = st.checkbox("Trim extra spaces", key="fix_trim")
    empty = st.checkbox("Remove completely empty rows and columns", key="fix_empty")
    case = st.checkbox("Make capital letters consistent (male, MALE, Male)", key="fix_case")
    dupes = st.checkbox("Remove repeated records (same answers, ignoring ID and time columns)", key="fix_dupes")
    cleaned, log = clean(raw, trim, empty, case, dupes)

    st.subheader("Spelling suggestions")
    found = pd.concat([spelling_suggestions(cleaned), similar_suggestions(cleaned)], ignore_index=True)
    if not found.empty:
        found = found.drop_duplicates(subset=["column", "found"])
        st.caption("Tick the ones you agree with.")
        # tick boxes, not a table: much easier to tap on a phone
        for row in found.to_dict("records"):
            c, old = row["column"], row["found"]
            key = f"spell|{c}|{old}"
            if st.checkbox(f"{c}: change '{old}' to '{row['change to']}' ({row['cells']} cells)", key=key):
                new = st.text_input("Change to (you can edit)", row["change to"], key=key + "|to").strip()
                if not new:
                    continue
                match = cleaned[c].map(lambda v: isinstance(v, str)
                                       and " ".join(v.split()).lower() == old.lower())
                if match.any():
                    cleaned.loc[match, c] = new
                    log.append(f"{c}: {int(match.sum())} cells changed ('{old}' to '{new}')")
    else:
        st.write("No likely typos found.")

with tab_review:
    st.write("Look at unusual numbers and decide. Nothing changes unless you press a button.")
    columns = [c for c in numeric_columns(cleaned) if not is_id(c)]
    if not columns:
        st.info("No number columns found.")
    else:
        c = st.selectbox("Number column", columns)
        current = apply_rules(cleaned, rules)[0][c]
        if current.notna().any():
            st.plotly_chart(px.box(x=current.dropna(), points="all", labels={"x": str(c)}))
            low_now, high_now = float(current.min()), float(current.max())
            st.write(f"Smallest {low_now:g}, middle {current.median():g}, largest {high_now:g}")
            codes = sorted(float(v) for v in current[current.isin(CODES)].unique())
            if codes and st.button(f"Treat {[f'{v:g}' for v in codes]} as missing"):
                rules.append({"column": c, "action": "codes", "codes": codes})
                st.rerun()
            left, right = st.columns(2)
            low = left.number_input("Lowest believable value", value=low_now, key=f"low{c}")
            high = right.number_input("Highest believable value", value=high_now, key=f"high{c}")
            outside = (current < low) | (current > high)
            st.write(f"{int(outside.sum())} values are outside your limits.")
            if outside.any():
                st.dataframe(cleaned.loc[outside[outside].index])
                st.caption("Check these against your questionnaires first.")
                first, second = st.columns(2)
                if first.button("Set them to missing"):
                    rules.append({"column": c, "action": "missing", "low": low, "high": high})
                    st.rerun()
                if second.button("Cap them at my limits (winsorize)"):
                    rules.append({"column": c, "action": "cap", "low": low, "high": high})
                    st.rerun()
    st.subheader("Combine answers")
    st.caption("Join small groups, for example Agree + Strongly agree. Decide this from your research question.")
    so_far = apply_rules(cleaned, rules)[0]
    choices = category_columns(so_far)
    if choices:
        q = st.selectbox("Question", choices, key="combine_q")
        counts = so_far[q].value_counts()
        st.write(", ".join(f"{a}: {n}" for a, n in counts.items()))
        picked = st.multiselect("Answers to join", list(counts.index), key=f"pick{q}")
        name = st.text_input("Name for the new group", key=f"name{q}").strip()
        if st.button("Combine", disabled=not (picked and name)):
            rules.append({"column": q, "action": "combine", "answers": picked, "name": name})
            st.rerun()
    if rules and st.button("Undo all changes on this page"):
        rules.clear()
        st.rerun()

final, rule_log = apply_rules(cleaned, rules)
log = log + rule_log

with tab_clean:
    st.subheader("Variable names (optional)")
    labels = {}
    if st.checkbox("Shorten long question headers (32 characters or less, Stata-friendly)", key="fix_names"):
        suggested = short_names(final.columns)
        if not suggested:
            st.write("Your column names are already short. Nothing to change.")
        else:
            st.caption("Edit any new name you do not like. Use letters, numbers and _ only.")
            table = pd.DataFrame({"question": [str(c) for c in suggested], "new name": list(suggested.values())})
            edited = st.data_editor(table, hide_index=True, disabled=["question"], key="rename_table")
            mapping = {}
            used = {str(c).lower() for c in final.columns if c not in suggested}
            for (old, auto), typed in zip(suggested.items(), edited["new name"]):
                typed = str(typed or "").strip()
                new = re.sub(r"[\s\-]+", "_", typed)  # "head age" becomes head_age
                why = name_problem(new, used)
                if why:
                    st.warning(f"'{typed}' was not used because {why}. '{auto}' is kept.")
                    new = auto
                base, i = new, 2
                while new.lower() in used:
                    new = f"{base[:29]}_{i}"
                    i += 1
                used.add(new.lower())
                mapping[old] = new
            final = final.rename(columns=mapping)
            labels = {new: str(old) for old, new in mapping.items()}
            log += [f"Renamed column: {new} = {old}" for new, old in labels.items()]
            codebook = pd.DataFrame({"name": list(labels), "question": list(labels.values())})
            st.download_button("Download codebook", codebook.to_csv(index=False), "codebook.csv")
            st.download_button("Download Stata labels (.do)", stata_labels(labels), "apply_labels.do")
    st.session_state["var_labels"] = labels

with tab_review:
    for line in rule_log:
        st.write("- " + line)

with tab_clean:
    st.subheader("Results")
    st.write(f"{len(final)} rows, {final.shape[1]} columns after cleaning")
    for line in log:
        st.write("- " + line)
    st.download_button("Download cleaned data", final.to_csv(index=False), "cleaned_data.csv")
    st.download_button("Download cleaning log", "\n".join(log) or "No changes made", "cleaning_log.txt")

with tab_explore:
    st.caption("Uses your cleaned data. Hover over a chart and click the camera icon to save it as a picture.")
    numbers, groups = numeric_columns(final), category_columns(final)
    if numbers:
        st.subheader("Number summary")
        summary = describe(final)
        st.dataframe(summary, hide_index=True)
        if st.button("Add number summary to report"):
            add_to_report({"title": "Summary of numbers", "lines": [], "tables": [summary], "chart": None})
        st.download_button("Download number summary", summary.to_csv(index=False), "number_summary.csv")
    if groups:
        st.subheader("Answer counts")
        g = st.selectbox("Question", groups)
        show_questions(g)
        table = frequencies(final, g)
        st.dataframe(table, hide_index=True)
        if st.button("Add this table and chart to report"):
            add_to_report({"title": str(g).strip(), "lines": [f"Percentages are of all {len(final)} respondents."],
                           "tables": [table], "chart": table})
        st.download_button("Download this table", table.to_csv(index=False), "frequency_table.csv")
        st.plotly_chart(px.bar(table, x="count", y="answer", orientation="h", text="percent", title=str(g))
                        .update_yaxes(autorange="reversed"))
    if numbers:
        st.subheader("Compare a number across groups")
        n = st.selectbox("Number", numbers, key="box_y")
        by = st.selectbox("Group by", ["(no groups)"] + groups)
        st.plotly_chart(px.box(final, y=n, x=None if by == "(no groups)" else by, points="all"))

with tab_model:
    st.caption("This suggests a model from the type of your outcome. You and your supervisor decide "
               "if it suits your question. A link between variables does not prove cause.")
    METHODS = ["Suggested from your outcome (linear, logit, probit, ordered)", "Two-group tests",
               "Correlation", "Multinomial logit", "Count model (Poisson or negative binomial)", "Tobit",
               "Heckman selection", "Instrumental variables (2SLS)", "Propensity score matching",
               "Panel: fixed or random effects"]
    method = st.selectbox("Method", METHODS)
    if method != METHODS[0]:
        extra_models(final, method, len(log))
    else:
        usable = numeric_columns(final) + category_columns(final, 15)
        if len(usable) < 2:
            st.info("Not enough usable columns.")
        else:
            y = st.selectbox("Outcome (Y)", usable)
            xs = st.multiselect("Explanatory variables (X)", [c for c in usable if c != y])
            show_questions(y, *xs)
            answers = list(final[y].dropna().unique())
            kind, event, order, use_log = None, None, None, False
            if len(answers) == 2:
                st.write("**Suggested: logit** (Y has two answers)")
                kind = st.radio("Model", ["logit", "probit"], horizontal=True)
                preferred = [a for a in answers if str(a).lower() in ("yes", "1", "1.0")]
                event = st.selectbox("Which answer are you predicting?", answers,
                                     index=answers.index(preferred[0]) if preferred else 0)
            elif y in numeric_columns(final):
                st.write("**Suggested: linear regression (OLS) with robust standard errors**")
                kind = "ols"
                s = final[y].dropna()
                if len(s) and s.min() > 0:
                    skewed = bool(s.skew() > 1)
                    if skewed:
                        st.write("This number is very skewed, so taking its log is suggested.")
                    use_log = st.checkbox("Use log of Y", value=skewed, key=f"log{y}")
            else:
                st.write("**Suggested: ordered logit** (if the answers have a natural order)")
                likert = sorted((a for a in answers if str(a).lower() in LIKERT),
                                key=lambda a: LIKERT.index(str(a).lower()))
                order = st.multiselect("Click the answers from lowest to highest", answers,
                                       default=likert if len(likert) == len(answers) else [], key=f"order{y}")
                if len(order) >= 3:
                    kind = "ordered"
                else:
                    st.info("Choose at least 3 answers in order. If they have no order, "
                            "this app has no model for that outcome yet.")

            if len(xs) == 1 and xs[0] not in numeric_columns(final):
                result = compare_groups(final, y, xs[0])
                if result:
                    st.write("**Simple group comparison:** " + small_p_text(result))

            settings = (y, tuple(xs), kind, str(event), str(order), use_log, len(log))
            if kind and xs and st.button("Run model"):
                try:
                    out = fit_model(final, y, xs, kind, event, order, use_log)
                    out["table"] = small_p(out["table"])
                    st.session_state["model"] = (settings, out)
                except Exception as error:
                    st.session_state["model"] = None
                    st.error(f"The model could not be estimated: {error}")

            saved = st.session_state.get("model")
            if saved and saved[0] == settings:
                out = saved[1]
                rows = f"Rows used: {out['n']} (left out because of missing answers: {out['dropped']})"
                st.write(rows)
                st.write(out["measures"])
                for warning in out["warnings"]:
                    st.warning(warning)
                st.dataframe(out["table"], hide_index=True)
                for note in out["notes"]:
                    st.caption(note)
                tables = [out["table"]]
                if "vif" in out:
                    st.write("Overlap check (VIF)")
                    st.dataframe(out["vif"], hide_index=True)
                    tables.append(out["vif"])
                st.download_button("Download results", out["table"].to_csv(index=False), "model_results.csv")
                if st.button("Add this model to report"):
                    name = {"ols": "Linear regression", "logit": "Logit model", "probit": "Probit model",
                            "ordered": "Ordered logit model"}[kind]
                    outcome = f"log of {str(y).strip()}" if use_log else str(y).strip()
                    lines = [f"Outcome: {outcome}" + (f" (predicting '{event}')" if event is not None else ""),
                             "Explanatory variables: " + "; ".join(str(x).strip() for x in xs),
                             rows, out["measures"], *out["notes"], *out["warnings"]]
                    add_to_report({"title": f"{name}: {outcome}", "lines": lines,
                                   "tables": tables, "chart": None})

with tab_report:
    items = st.session_state["report"]
    if not items:
        st.info("Go to Explore or Model and press an 'Add to report' button.")
    else:
        st.write("Your report has:")
        for i, item in enumerate(items, 1):
            st.write(f"{i}. {item['title']}")
        with_log = st.checkbox("Include the list of changes made to the data", value=True)
        st.download_button("Download Word report", word_report(items, log if with_log else []),
                           "survey_report.docx")
        if st.button("Empty the report"):
            items.clear()
            st.rerun()

footer()
