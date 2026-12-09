"""TRS-398 Rev.1 reference dosimetry for high-energy photon beams.

Implements the IAEA TRS-398 Rev.1 (2024) code of practice for absorbed dose to water in
megavoltage photon beams: corrections for influence quantities, consensus kQ,Q0 values for
23 cylindrical chamber types (plus published fits for a few chambers not in Rev.1), the FFF
volume-averaging correction, the dose at z_ref and z_max, and printable PDF worksheets.
"""

__version__ = "1.1.0"

from .beam_quality import kq_fit, kq_q0_from_intermediate, tpr2010_from_pdd10, tpr2010_from_pdd2010  # noqa: E402
from .calibration import CalibrationResult, Finding, PhotonCalibration  # noqa: E402
from .chambers import Chamber, ChamberNotFound, all_chambers, find_chambers, get_chamber, rev1_chambers  # noqa: E402
from .corrections import k_pol, k_s, k_tp, k_vol_fff, ks_linear, ks_quadratic  # noqa: E402

__all__ = [
    "__version__",
    "PhotonCalibration",
    "CalibrationResult",
    "Finding",
    "Chamber",
    "ChamberNotFound",
    "all_chambers",
    "find_chambers",
    "get_chamber",
    "rev1_chambers",
    "k_tp",
    "k_pol",
    "k_s",
    "ks_quadratic",
    "ks_linear",
    "k_vol_fff",
    "kq_fit",
    "kq_q0_from_intermediate",
    "tpr2010_from_pdd2010",
    "tpr2010_from_pdd10",
]
