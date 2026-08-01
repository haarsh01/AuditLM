"""Pure-Python paired-comparison statistics (blueprint §9.7, Phase 5).

Stdlib ``random``/``statistics``/``math`` only — no numpy/scipy/statsmodels, per the Phase 5 task's
explicit "no new stats dependency" requirement. Every function here has a known-answer test against
a hand-computed fixture (``tests/unit/test_stats.py``) — correctness, not just shape, is the point.
"""

from __future__ import annotations

from auditlm_core.stats.binary import McNemarResult, mcnemar
from auditlm_core.stats.bootstrap import (
    BootstrapMeanResult,
    BootstrapResult,
    bootstrap_mean_ci,
    paired_bootstrap_diff,
    paired_diff_variance,
)
from auditlm_core.stats.correction import benjamini_hochberg, holm_bonferroni
from auditlm_core.stats.effect_size import cohens_d_independent, cohens_d_paired
from auditlm_core.stats.normal import norm_cdf, norm_ppf
from auditlm_core.stats.power import mde, power_for_effect, required_n

__all__ = [
    "McNemarResult",
    "mcnemar",
    "BootstrapResult",
    "BootstrapMeanResult",
    "paired_bootstrap_diff",
    "bootstrap_mean_ci",
    "paired_diff_variance",
    "holm_bonferroni",
    "benjamini_hochberg",
    "cohens_d_paired",
    "cohens_d_independent",
    "norm_cdf",
    "norm_ppf",
    "mde",
    "power_for_effect",
    "required_n",
]
