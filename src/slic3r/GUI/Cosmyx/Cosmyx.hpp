#pragma once

// Entry points of the Cosmyx GUI module. Upstream GUI files include this one
// header, through a single hook line each, and call what the features declare.
// A feature declares its entry points in its own header in this folder, inside
// namespace Slic3r::GUI::Cosmyx, and appends one #include line for that header
// at the end of this file, so upstream GUI files never need another include
// line. The file merges with merge=union (see .gitattributes here), so branches
// that each append a line merge without a conflict; never edit another
// feature's line. It uses #pragma once rather than an include guard so that an
// appended line is always the last one.
//
// Declarations stay free of wxWidgets types where they can, so the header is
// cheap to include; logic that needs no wxWidgets at all lives in logic/ and is
// unit tested by cosmyx_tests.
