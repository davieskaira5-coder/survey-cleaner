### What this app does
It cleans survey data, shows summaries and charts, runs models and builds a Word report.
**You make every decision. The app records each change.**

### Before you start
- Use a **CSV, Excel (.xlsx) or Stata (.dta)** file. The first row must hold the column names, one row per respondent.
- **Online:** your file is sent to Streamlit's servers. Remove names, phone numbers, ID numbers and GPS locations first, and check that your consent form and supervisor allow it.
- **Sensitive data:** use the app on your own Windows computer, so the data stays there:
  1. Install [Python](https://www.python.org/downloads/) once. Tick **Add python.exe to PATH**.
  2. [Download the app](https://github.com/davieskaira5-coder/survey-cleaner/archive/refs/heads/main.zip), then right-click the ZIP and choose **Extract All**.
  3. Double-click **start.bat**. If Windows warns you, choose **More info**, then **Run anyway**, only if you downloaded it from this link.

### Steps
1. **Upload** your file.
2. **1. Clean:** tick the fixes you want. Tick spelling suggestions only if they are right.
   - **Variable names (optional):** tick the box to shorten long question headers. Double-click a **new name** to change it, then press **Enter**. Download the **codebook** to keep the full questions, and the **.do** file if you use Stata.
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
