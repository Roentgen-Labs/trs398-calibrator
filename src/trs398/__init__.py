"""TRS-398 Rev.1 reference dosimetry for high-energy photon and electron beams.

Implements the IAEA TRS-398 Rev.1 (2024) code of practice for absorbed dose to water in
megavoltage photon beams (Chapter 6: consensus kQ,Q0 for 23 cylindrical chamber types and the FFF
volume-averaging correction) and in high-energy electron beams (Chapter 7: Tables 20 and 21 for
plane-parallel and cylindrical chambers, 60Co or electron-beam calibration, cross-calibration), with
corrections for influence quantities, the dose at z_ref and z_max, and printable PDF worksheets.
Chambers that Rev.1 does not list use the values of the closest listed chamber, named on the worksheet.
"""

__version__ = "1.3.0"

from .beam_quality import kq_fit, kq_q0_from_intermediate, tpr2010_from_pdd10, tpr2010_from_pdd2010  # noqa: E402
from .calibration import CalibrationResult, Finding, PhotonCalibration  # noqa: E402
from .chambers import Chamber, ChamberNotFound, all_chambers, find_chambers, get_chamber, rev1_chambers  # noqa: E402
from .corrections import k_pol, k_s, k_tp, k_vol_fff, ks_linear, ks_quadratic  # noqa: E402
from .electrons import (  # noqa: E402
    CrossCalibration,
    ElectronCalibration,
    ElectronChamber,
    ElectronResult,
    calibration_from_dict,
    cross_calibrate,
    electron_chambers,
    get_electron_chamber,
    r50_from_i50,
    rev1_electron_chambers,
    z_ref_electron,
)
from .logo import Logo, LogoError, load_logo  # noqa: E402
from .matches import ChamberMatch  # noqa: E402

__all__ = [
    "__version__",
    "PhotonCalibration",
    "CalibrationResult",
    "Finding",
    "Chamber",
    "ChamberMatch",
    "Logo",
    "LogoError",
    "load_logo",
    "ChamberNotFound",
    "all_chambers",
    "find_chambers",
    "get_chamber",
    "rev1_chambers",
    "ElectronCalibration",
    "ElectronResult",
    "ElectronChamber",
    "CrossCalibration",
    "calibration_from_dict",
    "cross_calibrate",
    "electron_chambers",
    "rev1_electron_chambers",
    "get_electron_chamber",
    "r50_from_i50",
    "z_ref_electron",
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
