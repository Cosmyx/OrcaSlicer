// List of the Cosmyx print option extenders, one line per feature:
//
//     COSMYX_EXTENDER(extend_<feature>)
//
// The includer defines COSMYX_EXTENDER before including this file:
// ConfigDefExtensions.hpp declares each extender, ConfigDefExtensions.cpp
// calls it, and the cosmyx_tests suite runs it. The extender itself is defined
// in the feature's own source file in this folder.
//
// A feature appends its line at the end of the file and never edits another
// line. The file merges with merge=union (see .gitattributes here), so
// branches that each append a line merge without a conflict. Order carries no
// meaning. This file has no include guard on purpose: it is included once per
// definition of COSMYX_EXTENDER.
