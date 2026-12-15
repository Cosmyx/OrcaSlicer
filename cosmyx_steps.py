# Cosmyx build steps, run in this order by ci.py before "Build all" builds.
#
# One line per step, exactly: run("cosmyx-src/<feature>/<script>.py")
# ci.py reads only those lines; anything else here is ignored.
# Each script ships with its test and runs from the repository root on a
# fresh checkout. This file is merged by union (.gitattributes): a feature
# branch appends its line, and a stacked branch appends after its parent's
# line, so the line order is the run order.
run("cosmyx-src/languages/apply_languages.py")
run("cosmyx-src/branding/apply_branding.py")
run("cosmyx-src/rename/rename_to_cosmoslice.py")
run("cosmyx-src/packages/rename_packages.py")
run("cosmyx-src/update-check/point_update_check.py")
run("cosmyx-src/version/set_cosmyx_version.py")
