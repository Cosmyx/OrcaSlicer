#pragma once

// The one Cosmyx header GCode.cpp includes. A feature that acts on G-code
// generation appends one #include line for its own header at the end of this
// file, so GCode.cpp never needs another include line. The file merges with
// merge=union (see .gitattributes here), so branches that each append a line
// merge without a conflict; never edit another feature's line.
