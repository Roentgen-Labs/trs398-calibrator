"""Reference values and limits used throughout the code of practice."""

from __future__ import annotations

#: Reference air temperature for chamber calibration, degrees Celsius (TRS-398 default).
T0_C: float = 20.0
#: Reference air pressure for chamber calibration, kPa.
P0_KPA: float = 101.325
#: Offset between the Celsius and Kelvin scales used in Rev.1 (the 2000 edition used 273.2).
KELVIN_OFFSET: float = 273.15

#: Nominal TPR20,10 of a 60Co beam; the kQ fit (Rev.1 Eq. 34) is forced to 1 here.
TPR_CO60: float = 0.57

#: TPR20,10 range tabulated in Rev.1 Table 16. The fit is extrapolated outside it.
TPR_TABLE_MIN: float = 0.56
TPR_TABLE_MAX: float = 0.82
#: Hard limits: values outside are almost certainly a data-entry error.
TPR_ABS_MIN: float = 0.50
TPR_ABS_MAX: float = 0.86

#: Relative humidity range within which k_h = 1 can be assumed (percent).
RH_MIN: float = 20.0
RH_MAX: float = 80.0

#: Reference-class chamber criteria (TRS-398 Rev.1, Section 4.2.1).
POLARITY_EFFECT_LIMIT: float = 0.004  # |k_pol - 1| should stay below 0.4 %
LEAKAGE_LIMIT: float = 0.001  # leakage below 0.1 % of the reading

#: Above this the recombination correction deserves investigation.
KS_REVIEW_LIMIT: float = 1.05

#: TPR20,10 of a typical 10 MV FFF beam. Rev.1 covers FFF beams up to 10 MV.
FFF_TPR_UPPER: float = 0.74

#: Reference conditions for Dw in high-energy photon beams (Rev.1 Table 15).
REFERENCE_CONDITIONS = {
    "phantom": "Water",
    "chamber_type": "Cylindrical",
    "z_ref_g_cm2": 10.0,
    "reference_point": "On the central axis at the centre of the cavity volume",
    "distance_cm": 100.0,
    "field_size_cm": 10.0,
}

#: Typical depth of dose maximum (cm) for orientation only; always use measured values.
TYPICAL_ZMAX_CM = {
    "Co-60": 0.5,
    "4 MV": 1.0,
    "6 MV": 1.5,
    "10 MV": 2.5,
    "15 MV": 3.0,
    "18 MV": 3.3,
    "20 MV": 3.5,
    "25 MV": 4.0,
}
