* TIME SERIES: one price, month after month
* By Davies Deluxe Kaira, HyperLogic Tech

*=== 1. Folder and import ===
clear all
set more off
cd "C:\Users\YOURNAME\Documents\stata_practice"
import delimited using "practice_prices.csv", ///
    varnames(1) case(lower) clear
* Row 1 = variable names. Check number columns
* are not str (text) before going on:
describe

*=== 2. Tell Stata the time ===
generate mdate = monthly(period, "YM")
format mdate %tm
tsset mdate
generate month = month(dofm(mdate))
generate lprice = ln(maize_price_mwk)

*=== 3. Plot ===
tsline maize_price_mwk
graph export price_plot.png, replace

*=== 4. Stationarity ===
dfuller lprice, trend lags(1)
dfuller D.lprice, lags(1)

*=== 5. Model the monthly change ===
regress D.lprice LD.lprice i.month
estat bgodfrey, lags(1)
