### What this app does
It cleans survey data, shows summaries and charts, runs models and builds a Word report.
**You make every decision. The app records each change.**

### Before you start
- Use a **CSV, Excel (.xlsx) or Stata (.dta)** file. The first row must hold the column names, one row per respondent.
- If you are using this app **online**, do not upload real respondent data.

### Steps
1. **Upload** your file.
2. **1. Clean:** tick the fixes you want. Tick spelling suggestions only if they are right.
3. **2. Review and combine:** check unusual numbers against your questionnaires. Join small groups of answers.
4. **3. Explore:** tables and charts. Press **Add to report** for the ones you want.
5. **4. Model:** choose a method, your variables, then **Run**.
6. **5. Report:** download the Word report. Also download the cleaned data and log from tab 1.

### Words used
- **Outcome (Y):** what you want to explain, such as income.
- **Explanatory (X):** what may explain it, such as age or farm size.
- **p-value:** below 0.05 is usually called statistically significant. It does not prove cause.

### Which method?
| Your question | Method |
|---|---|
| Explain a number (income, yield) | Suggested: linear regression |
| Explain yes or no | Suggested: logit or probit |
| Explain ordered answers (disagree to agree) | Suggested: ordered logit |
| Explain a choice with no order (crop grown) | Multinomial logit |
| Explain a count (number of failures) | Count model (Poisson or negative binomial) |
| Compare a number between two groups | Two-group tests |
| See how numbers move together | Correlation |
| Outcome piles up at a limit (many zero sales) | Tobit |
| Outcome seen only for some people (sales only for those who sell) | Heckman selection |
| An X is affected by Y or by hidden factors | Instrumental variables |
| Compare participants with similar non-participants | Propensity score matching |
| Same households or firms observed several times | Panel: fixed or random effects |

### Extra care
- **Heckman:** needs a variable that affects who takes part, but not the outcome.
- **Instrumental variables:** the instrument must be justified by theory. F below 10 means it is weak.
- **Matching:** check the gaps after matching are below 0.1.
- **Panel:** needs an ID column that repeats across periods.
- A method that runs is not automatically correct. **Ask your supervisor.**
