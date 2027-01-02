* PANEL data: same farmers, several years
* By Davies Deluxe Kaira, HyperLogic Tech

*=== 1. Folder and import ===
clear all
set more off
cd "C:\Users\YOURNAME\Documents\stata_practice"
import delimited using "practice_panel.csv", ///
    varnames(1) case(lower) clear
* Row 1 = variable names. Check number columns
* are not str (text) before going on:
describe

*=== 2. Check the panel ===
misstable summarize
isid farmer_id year
xtset farmer_id year
xtdescribe
xtsum maize_kg fertiliser_bags

*=== 3. Pooled regression ===
regress maize_kg farm_size_ha fertiliser_bags ///
    i.year, vce(cluster farmer_id)

*=== 4. Fixed and random effects ===
xtreg maize_kg farm_size_ha fertiliser_bags ///
    i.year, fe
estimates store fe
xtreg maize_kg farm_size_ha fertiliser_bags ///
    i.year, re
estimates store re
hausman fe re, sigmamore

*=== 5. Final model ===
xtreg maize_kg farm_size_ha fertiliser_bags ///
    i.year, fe vce(cluster farmer_id)
