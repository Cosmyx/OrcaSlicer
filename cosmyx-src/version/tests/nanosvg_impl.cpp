// libslic3r leaves the nanosvg implementation to each executable that links it, as
// Orca's own test mains do, so these tests compile it here to link.
#define NANOSVG_IMPLEMENTATION
#include "nanosvg/nanosvg.h"
#define NANOSVGRAST_IMPLEMENTATION
#include "nanosvg/nanosvgrast.h"
