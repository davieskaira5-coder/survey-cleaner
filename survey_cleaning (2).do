* CROSS-SECTIONAL survey: clean and analyse
* By Davies Deluxe Kaira, HyperLogic Tech

*=== 1. Working folder ===
clear all
set more off
cd "C:\Users\YOURNAME\Documents"
capture mkdir stata_practice
cd stata_practice
pwd

*=== 2. Log and import ===
capture log close
log using cleaning.log, replace text
import delimited using "practice_farmers.csv", ///
    varnames(1) case(lower) clear
* Row 1 = variable names. Check number columns
* are not str (text) before going on:
describe

*=== 3. Look at the data ===
describe
browse
summarize
tabulate district
tabulate gender

*=== 4. Spaces, empty rows, capitals ===
ds, has(type string)
foreach v in `r(varlist)' {
    replace `v' = strtrim(stritrim(`v'))
}
egen filled = rownonmiss(_all), strok
drop if filled == 0
drop filled
replace district = strproper(district)
replace gender   = strproper(gender)

*=== 5. Spelling and repeated records ===
replace district = "Lilongwe" ///
    if district == "Lilongwee"
ds farmer_id, not
local answers `r(varlist)'
duplicates report `answers'
duplicates drop `answers', force

*=== 6. Impossible numbers ===
summarize age, detail
mvdecode age, mv(999)
list farmer_id age if age > 100 & !missing(age)
replace age = . if age > 100 & !missing(age)

*=== 7. Check and save ===
count
misstable summarize
save farmers_clean.dta, replace

*=== 8. Explore ===
summarize age farm_size_ha maize_kg
tabulate district
tabstat maize_kg, by(used_fertiliser) ///
    statistics(n mean sd)
histogram maize_kg, frequency
graph export maize_hist.png, replace

*=== 9. Analysis ===
encode used_fertiliser, generate(fert)
ttest maize_kg, by(fert)
regress maize_kg farm_size_ha i.fert, vce(robust)
estat vif

*=== 10. Finish ===
export delimited using farmers_clean.csv, replace
log close
