from __future__ import annotations

import os
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter
from matplotlib.ticker import FuncFormatter

DEFAULT_NON_MANDATORY_PURPOSES = [
    "escort",
    "shopping",
    "othmaint",
    "social",
    "eatout",
    "othdiscr",
]

DEFAULT_MAINT_PURPOSES = ["escort", "shopping", "othmaint"]
DEFAULT_DISC_PURPOSES = ["social", "eatout", "othdiscr"]

DEFAULT_TIME_RATIO_SEGMENTS = {
    "work": "work",
    "school": "school",
    "univ": "univ",
    "maint": "maint",
    "disc": "disc",
    "atwork": "atwork",
    "joint": "disc",
}

DEFAULT_OCCUPANCY_FACTORS = {
    "DRIVEALONE": 1.0,
    "SHARED2": 0.86,
    "SHARED3": 0.56,
}

DEFAULT_PURPOSE_NAME_MAP = {
    "disc": "disc",
    "eatout": "Eatout",
    "escort": "Escort",
    "joint": "joint",
    "maint": "maint",
    "othdiscr": "Other Discretionary",
    "othmaint": "Other Maintenance",
    "school": "school",
    "shopping": "Shopping",
    "social": "Social",
    "univ": "univ",
    "work": "work",
    "atwork": "atwork",
}

DEFAULT_AUTO_SUFFICIENCY_LABELS = [
    "Zero auto",
    "Auto < num workers",
    "Auto >= num workers",
]

DEFAULT_PURPOSE_GROUP_ORDER = [
    "work",
    "school",
    "univ",
    "maint",
    "disc",
    "atwork",
    "joint",
]


def format_purpose_label(
    purpose_values: list[str],
    purpose_name_map: dict[str, str] | None = None,
) -> str:
    """Return a stable, human-readable purpose label for a member segment."""
    if purpose_name_map is None:
        purpose_name_map = DEFAULT_PURPOSE_NAME_MAP

    ordered_values = sorted(purpose_values)
    return "/".join(
        purpose_name_map.get(value, value.title()) for value in ordered_values
    )


def sort_modes(frame: pd.DataFrame, mode_order: dict[str, int]) -> pd.DataFrame:
    """Sort rows by mode using model utility-spec column ordering."""
    return frame.sort_values(
        by="mode",
        key=lambda series: series.map(mode_order),
    ).reset_index(drop=True)


def assign_purpose_group(
    chooser_frame: pd.DataFrame,
    *,
    maint_purposes: list[str] | None = None,
    disc_purposes: list[str] | None = None,
) -> pd.DataFrame:
    """Assign grouped tour-purpose labels used by template-aligned summaries."""
    if maint_purposes is None:
        maint_purposes = DEFAULT_MAINT_PURPOSES
    if disc_purposes is None:
        disc_purposes = DEFAULT_DISC_PURPOSES

    grouped = chooser_frame.copy()
    purpose_series = grouped.get("tour_purpose", pd.Series(index=grouped.index)).astype(str)
    is_joint = grouped.get("is_joint", False)
    if not isinstance(is_joint, pd.Series):
        is_joint = pd.Series(bool(is_joint), index=grouped.index)
    is_joint = is_joint.fillna(False).astype(bool)

    grouped["purpose_group"] = np.select(
        [
            is_joint,
            purpose_series.eq("work"),
            purpose_series.eq("school"),
            purpose_series.eq("univ"),
            purpose_series.isin(maint_purposes),
            purpose_series.isin(disc_purposes),
            purpose_series.eq("atwork"),
        ],
        ["joint", "work", "school", "univ", "maint", "disc", "atwork"],
        default="",
    )
    return grouped


def summarise_observed_vs_estimated_distributions(
    model_obj: Any,
    main_data_obj: Any,
    atwork_data_obj: Any | None = None,
    purpose_name_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Summarise observed and estimated mode shares by grouped purpose histograms."""
    mode_names = list(main_data_obj.spec.columns[3:])
    choice_code_map = dict(enumerate(mode_names, start=1))
    mode_order = {mode_name: index for index, mode_name in enumerate(mode_names)}

    purpose_distribution_frames: list[pd.DataFrame] = []

    main_choosers = assign_purpose_group(main_data_obj.chooser_data.copy())
    atwork_choosers: pd.DataFrame | None = None
    if atwork_data_obj is not None:
        atwork_choosers = assign_purpose_group(atwork_data_obj.chooser_data.copy())
        atwork_choosers["tour_purpose"] = "atwork"
        atwork_choosers["purpose_group"] = "atwork"

    for member in model_obj:
        member_probs = member.probability(return_format="dataframe").copy()
        if member_probs.empty:
            continue

        member_probs = member_probs.rename(columns=choice_code_map)
        member_probs = member_probs.reindex(columns=mode_names, fill_value=0)

        main_overlap = int(member_probs.index.isin(main_choosers.index).sum())
        atwork_overlap = 0
        chooser_source = main_choosers
        if atwork_choosers is not None:
            atwork_overlap = int(member_probs.index.isin(atwork_choosers.index).sum())
            if atwork_overlap > main_overlap:
                chooser_source = atwork_choosers

        member_choosers = chooser_source.reindex(member_probs.index).dropna(
            subset=["override_choice"]
        )
        member_probs = member_probs.reindex(member_choosers.index).fillna(0)
        if member_choosers.empty:
            continue

        member_choosers = member_choosers.dropna(subset=["purpose_group"])
        if member_choosers.empty:
            continue

        purpose_values = [
            purpose
            for purpose in DEFAULT_PURPOSE_GROUP_ORDER
            if purpose in member_choosers["purpose_group"].astype(str).unique()
        ]
        for purpose_value in purpose_values:
            purpose_choosers = member_choosers.loc[
                member_choosers["purpose_group"].eq(purpose_value)
            ]
            if purpose_choosers.empty:
                continue

            purpose_probs = member_probs.reindex(purpose_choosers.index).fillna(0)
            purpose_label = format_purpose_label(
                [purpose_value],
                purpose_name_map=purpose_name_map,
            )

            observed_counts = purpose_choosers["override_choice"].value_counts().reindex(
                mode_names,
                fill_value=0,
            )
            predicted_counts = purpose_probs.sum(axis=0).reindex(mode_names, fill_value=0)

            purpose_frame = pd.DataFrame(
                {
                    "purpose": purpose_label,
                    "member_title": member.title,
                    "mode": mode_names,
                    "observed_count": observed_counts.values,
                    "predicted_count": predicted_counts.values,
                    "n_tours": int(observed_counts.sum()),
                }
            )
            observed_total = purpose_frame["observed_count"].sum()
            predicted_total = purpose_frame["predicted_count"].sum()
            purpose_frame["observed_share"] = (
                purpose_frame["observed_count"] / observed_total
            )
            purpose_frame["predicted_share"] = (
                purpose_frame["predicted_count"] / predicted_total
            )
            purpose_frame = sort_modes(purpose_frame, mode_order=mode_order)
            purpose_distribution_frames.append(purpose_frame)

    if not purpose_distribution_frames:
        raise ValueError("No non-empty member probability tables were found for plotting.")

    summary = pd.concat(purpose_distribution_frames, ignore_index=True)
    summary = (
        summary.groupby(["purpose", "mode"], as_index=False)[
            ["observed_count", "predicted_count"]
        ]
        .sum()
        .assign(member_title="purpose_aggregate")
    )
    summary["n_tours"] = summary.groupby("purpose")["observed_count"].transform("sum")
    summary["observed_share"] = (
        summary["observed_count"] / summary.groupby("purpose")["observed_count"].transform("sum")
    )
    summary["predicted_share"] = (
        summary["predicted_count"]
        / summary.groupby("purpose")["predicted_count"].transform("sum")
    )

    summary = pd.concat(
        [
            sort_modes(
                summary.loc[summary["purpose"].eq(purpose)].copy(),
                mode_order=mode_order,
            )
            for purpose in summary["purpose"].drop_duplicates().tolist()
        ],
        ignore_index=True,
    )

    total_distribution = (
        summary.groupby("mode", as_index=False)[["observed_count", "predicted_count"]]
        .sum()
        .assign(purpose="Total", member_title="total")
    )
    total_distribution["n_tours"] = int(total_distribution["observed_count"].sum())
    total_distribution["observed_share"] = (
        total_distribution["observed_count"] / total_distribution["observed_count"].sum()
    )
    total_distribution["predicted_share"] = (
        total_distribution["predicted_count"] / total_distribution["predicted_count"].sum()
    )
    total_distribution = sort_modes(total_distribution, mode_order=mode_order)

    plot_purposes = [
        format_purpose_label([purpose], purpose_name_map=purpose_name_map)
        for purpose in DEFAULT_PURPOSE_GROUP_ORDER
        if format_purpose_label([purpose], purpose_name_map=purpose_name_map)
        in summary["purpose"].drop_duplicates().tolist()
    ]
    summary = pd.concat([summary, total_distribution], ignore_index=True)
    plot_purposes.append("Total")

    display_table = summary[
        [
            "purpose",
            "mode",
            "observed_count",
            "predicted_count",
            "observed_share",
            "predicted_share",
        ]
    ].copy()

    return {
        "summary": summary,
        "display_table": display_table,
        "plot_purposes": plot_purposes,
        "mode_names": mode_names,
    }


def summarise_observed_vs_estimated_by_auto_sufficiency(
    model_obj: Any,
    main_data_obj: Any,
    atwork_data_obj: Any | None = None,
) -> dict[str, Any]:
    """Summarise observed and estimated mode shares by auto sufficiency group."""
    required_columns = {"override_choice", "auto_ownership", "num_workers"}
    missing_columns = required_columns.difference(main_data_obj.chooser_data.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"Missing chooser columns for auto sufficiency summary: {missing}")

    mode_names = list(main_data_obj.spec.columns[3:])
    choice_code_map = dict(enumerate(mode_names, start=1))
    mode_order = {mode_name: index for index, mode_name in enumerate(mode_names)}

    group_distribution_frames: list[pd.DataFrame] = []

    main_choosers = main_data_obj.chooser_data.copy()
    atwork_choosers: pd.DataFrame | None = None
    if atwork_data_obj is not None:
        atwork_choosers = atwork_data_obj.chooser_data.copy()

    for member in model_obj:
        member_probs = member.probability(return_format="dataframe").copy()
        if member_probs.empty:
            continue

        member_probs = member_probs.rename(columns=choice_code_map)
        member_probs = member_probs.reindex(columns=mode_names, fill_value=0)

        main_overlap = int(member_probs.index.isin(main_choosers.index).sum())
        atwork_overlap = 0
        chooser_source = main_choosers
        if atwork_choosers is not None:
            atwork_overlap = int(member_probs.index.isin(atwork_choosers.index).sum())
            if atwork_overlap > main_overlap:
                chooser_source = atwork_choosers

        member_choosers = chooser_source.reindex(member_probs.index).dropna(
            subset=["override_choice"]
        )
        member_probs = member_probs.reindex(member_choosers.index).fillna(0)
        if member_choosers.empty:
            continue

        member_choosers = member_choosers.copy()
        member_choosers["auto_sufficiency_group"] = np.select(
            [
                member_choosers["auto_ownership"].eq(0),
                member_choosers["auto_ownership"].gt(0)
                & member_choosers["auto_ownership"].lt(member_choosers["num_workers"]),
                member_choosers["auto_ownership"].gt(0)
                & member_choosers["auto_ownership"].ge(member_choosers["num_workers"]),
            ],
            DEFAULT_AUTO_SUFFICIENCY_LABELS,
            default="",
        )
        member_choosers = member_choosers.dropna(subset=["auto_sufficiency_group"])
        if member_choosers.empty:
            continue

        for group_label in DEFAULT_AUTO_SUFFICIENCY_LABELS:
            group_choosers = member_choosers.loc[
                member_choosers["auto_sufficiency_group"].eq(group_label)
            ]
            if group_choosers.empty:
                continue

            group_probs = member_probs.reindex(group_choosers.index).fillna(0)
            observed_counts = group_choosers["override_choice"].value_counts().reindex(
                mode_names,
                fill_value=0,
            )
            predicted_counts = group_probs.sum(axis=0).reindex(mode_names, fill_value=0)

            group_frame = pd.DataFrame(
                {
                    "auto_sufficiency_group": group_label,
                    "member_title": member.title,
                    "mode": mode_names,
                    "observed_count": observed_counts.values,
                    "predicted_count": predicted_counts.values,
                    "n_tours": int(observed_counts.sum()),
                }
            )
            observed_total = group_frame["observed_count"].sum()
            predicted_total = group_frame["predicted_count"].sum()
            group_frame["observed_share"] = group_frame["observed_count"] / observed_total
            group_frame["predicted_share"] = (
                group_frame["predicted_count"] / predicted_total
            )
            group_frame = sort_modes(group_frame, mode_order=mode_order)
            group_distribution_frames.append(group_frame)

    if not group_distribution_frames:
        raise ValueError("No non-empty member probability tables were found for plotting.")

    summary = pd.concat(group_distribution_frames, ignore_index=True)
    summary = (
        summary.groupby(["auto_sufficiency_group", "mode"], as_index=False)[
            ["observed_count", "predicted_count"]
        ]
        .sum()
        .assign(member_title="auto_sufficiency_aggregate")
    )
    summary["n_tours"] = summary.groupby("auto_sufficiency_group")["observed_count"].transform(
        "sum"
    )
    summary["observed_share"] = summary["observed_count"] / summary.groupby(
        "auto_sufficiency_group"
    )["observed_count"].transform("sum")
    summary["predicted_share"] = summary["predicted_count"] / summary.groupby(
        "auto_sufficiency_group"
    )["predicted_count"].transform("sum")

    ordered_groups = [
        group
        for group in DEFAULT_AUTO_SUFFICIENCY_LABELS
        if group in summary["auto_sufficiency_group"].unique()
    ]
    summary = pd.concat(
        [
            sort_modes(
                summary.loc[summary["auto_sufficiency_group"].eq(group)].copy(),
                mode_order=mode_order,
            )
            for group in ordered_groups
        ],
        ignore_index=True,
    )

    total_distribution = (
        summary.groupby("mode", as_index=False)[["observed_count", "predicted_count"]]
        .sum()
        .assign(auto_sufficiency_group="Total", member_title="total")
    )
    total_distribution["n_tours"] = int(total_distribution["observed_count"].sum())
    total_distribution["observed_share"] = (
        total_distribution["observed_count"] / total_distribution["observed_count"].sum()
    )
    total_distribution["predicted_share"] = (
        total_distribution["predicted_count"] / total_distribution["predicted_count"].sum()
    )
    total_distribution = sort_modes(total_distribution, mode_order=mode_order)

    plot_groups = ordered_groups.copy()
    summary = pd.concat([summary, total_distribution], ignore_index=True)
    plot_groups.append("Total")

    display_table = summary[
        [
            "auto_sufficiency_group",
            "mode",
            "observed_count",
            "predicted_count",
            "observed_share",
            "predicted_share",
        ]
    ].copy()

    return {
        "summary": summary,
        "display_table": display_table,
        "plot_groups": plot_groups,
        "mode_names": mode_names,
    }


def plot_observed_vs_estimated_distributions(
    distribution_summary: pd.DataFrame,
    mode_names: list[str],
    plot_purposes: list[str],
    *,
    ncols: int = 3,
    segment_column: str = "purpose",
    suptitle: str = "Observed vs estimated tour mode distributions by purpose",
) -> Figure:
    """Plot observed and estimated mode shares by purpose and in total."""
    mode_order = {mode_name: index for index, mode_name in enumerate(mode_names)}
    nrows = int(np.ceil(len(plot_purposes) / ncols))

    figure, axes = plt.subplots(
        nrows=nrows,
        ncols=ncols,
        figsize=(22, 5 * nrows),
        constrained_layout=True,
        sharey=True,
    )
    axes_list = np.atleast_1d(axes).ravel()
    bar_width = 0.42
    x = np.arange(len(mode_names))

    for axis, purpose_label in zip(axes_list, plot_purposes):
        purpose_data = sort_modes(
            distribution_summary.loc[
                distribution_summary[segment_column].eq(purpose_label)
            ].copy(),
            mode_order=mode_order,
        )
        axis.bar(
            x - bar_width / 2,
            purpose_data["observed_share"],
            width=bar_width,
            label="Observed",
            alpha=0.8,
        )
        axis.bar(
            x + bar_width / 2,
            purpose_data["predicted_share"],
            width=bar_width,
            label="Estimated",
            alpha=0.8,
        )
        axis.set_title(f"{purpose_label}\nN = {int(purpose_data['n_tours'].iat[0]):,}")
        axis.set_xticks(x)
        axis.set_xticklabels(mode_names, rotation=45, ha="right")
        axis.yaxis.set_major_formatter(PercentFormatter(1))
        axis.grid(True, axis="y", alpha=0.2)
        axis.set_axisbelow(True)

    for axis in axes_list[len(plot_purposes):]:
        axis.set_visible(False)

    axes_list[0].set_ylabel("Share of tours")
    axes_list[0].legend()
    figure.suptitle(suptitle, y=1.02)
    return figure


def get_parameter_values(model_obj: Any, data_obj: Any) -> pd.Series:
    """Return model parameter values from fitted results or input coefficients."""
    if hasattr(model_obj, "pf"):
        parameter_frame = model_obj.pf.copy()
        if "best" in parameter_frame.columns:
            return parameter_frame["best"]
        if "value" in parameter_frame.columns:
            return parameter_frame["value"]

    coefficient_frame = data_obj.coefficients.copy()
    if "coefficient_name" in coefficient_frame.columns:
        coefficient_frame = coefficient_frame.set_index("coefficient_name")
    return coefficient_frame["value"]


def build_purpose_segments(
    main_data_obj: Any,
    atwork_data_obj: Any,
    non_mandatory_purposes: list[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Build chooser and coefficient segment metadata for each purpose group."""
    chooser_data = assign_purpose_group(main_data_obj.chooser_data)
    ret: dict[str, dict[str, Any]] = {}

    segment_metadata = {
        "work": ("work", 0.3),
        "school": ("school", 0.3),
        "univ": ("univ", 0.3),
        "maint": ("maint", 0.3),
        "disc": ("disc", 0.3),
        "joint": ("disc", 0.3),
    }

    for purpose_group, (coefficient_suffix, income_exponent) in segment_metadata.items():
        purpose_choosers = chooser_data.loc[
            chooser_data["purpose_group"].eq(purpose_group)
        ].copy()
        if not purpose_choosers.empty:
            ret[purpose_group] = {
                "chooser_data": purpose_choosers,
                "coefficient_suffix": coefficient_suffix,
                "income_exponent": income_exponent,
            }

    if atwork_data_obj is not None:
        atwork_chooser_data = assign_purpose_group(
            atwork_data_obj.chooser_data
        )
        if not atwork_chooser_data.empty:
            ret["atwork"] = {
                "chooser_data": atwork_chooser_data.copy(),
                "coefficient_suffix": "atwork",
                "income_exponent": 0.5,
            }

    return ret
def analyse_tour_mode_income_and_ivt(
    model_obj: Any,
    main_data_obj: Any,
    atwork_data_obj: Any,
    atwork_tour_mc_data_path: str,
    *,
    minimum_income_for_calculation: float = 1_000.0,
    plot_income_cap: float = 300_000.0,
    occupancy_factors: dict[str, float] | None = None,
    time_ratio_segments: dict[str, str] | None = None,
    non_mandatory_purposes: list[str] | None = None,
) -> dict[str, pd.DataFrame]:
    """Compute income sensitivity and IVT-ratio summaries for tour mode choice.

    Returns a dictionary with these DataFrames:
    - income_parameters
    - income_analysis
    - income_plot
    - income_summary
    - ivt_ratio_summary
    """
    if occupancy_factors is None:
        occupancy_factors = DEFAULT_OCCUPANCY_FACTORS
    if time_ratio_segments is None:
        time_ratio_segments = DEFAULT_TIME_RATIO_SEGMENTS

    purpose_segments = build_purpose_segments(
        main_data_obj,
        atwork_data_obj,
        non_mandatory_purposes=non_mandatory_purposes,
    )
    parameter_values = get_parameter_values(model_obj, main_data_obj)

    atwork_coefficients_path = os.path.join(
        atwork_tour_mc_data_path,
        "tour_mode_choice_coefficients.csv",
    )
    atwork_parameter_values: pd.Series | None = None
    if os.path.exists(atwork_coefficients_path):
        atwork_parameter_values = pd.read_csv(atwork_coefficients_path).set_index(
            "coefficient_name"
        )["value"]

    def get_segment_parameter(parameter_name: str, coefficient_suffix: str) -> float:
        parameter_key = f"{parameter_name}_{coefficient_suffix}"
        if parameter_key in parameter_values.index:
            return float(parameter_values[parameter_key])
        if (
            atwork_parameter_values is not None
            and parameter_key in atwork_parameter_values.index
        ):
            return float(atwork_parameter_values[parameter_key])
        raise KeyError(f"Missing parameter value for '{parameter_key}'.")

    def ivt_ratio(
        parameter_name: str,
        coefficient_suffix: str,
        coef_ivt: float,
        *,
        allow_missing: bool = False,
    ) -> float:
        try:
            return get_segment_parameter(parameter_name, coefficient_suffix) / coef_ivt
        except KeyError:
            if allow_missing:
                return float("nan")
            raise
        except ZeroDivisionError:
            if allow_missing:
                return float("nan")
            raise

    segment_parameter_rows: list[dict[str, Any]] = []
    analysis_frames: list[pd.DataFrame] = []

    for purpose_label, metadata in purpose_segments.items():
        coefficient_suffix = metadata["coefficient_suffix"]
        coef_ivt = get_segment_parameter("coef_ivt", coefficient_suffix)
        coef_cost = get_segment_parameter("coef_cost", coefficient_suffix)

        segment_parameter_rows.append(
            {
                "purpose": purpose_label,
                "coefficient_segment": coefficient_suffix,
                "coef_ivt": coef_ivt,
                "coef_cost": coef_cost,
                "income_exponent": metadata["income_exponent"],
            }
        )

        purpose_choosers = metadata["chooser_data"][["income", "tour_type"]].copy()
        purpose_choosers = purpose_choosers.rename(columns={"income": "household_income"})
        purpose_choosers["household_income"] = purpose_choosers["household_income"].astype(
            float
        )
        purpose_choosers["income_for_calculation"] = purpose_choosers[
            "household_income"
        ].clip(lower=minimum_income_for_calculation)

        for occupancy_label, occupancy_factor in occupancy_factors.items():
            purpose_analysis = purpose_choosers.copy()
            purpose_analysis["purpose"] = purpose_label
            purpose_analysis["occupancy"] = occupancy_label
            purpose_analysis["occupancy_factor"] = occupancy_factor
            purpose_analysis["income_exponent"] = metadata["income_exponent"]
            purpose_analysis["cost_sensitivity_factor"] = occupancy_factor / (
                purpose_analysis["income_for_calculation"] ** metadata["income_exponent"]
            )
            purpose_analysis["value_of_time"] = 60 * coef_ivt / (
                coef_cost * purpose_analysis["cost_sensitivity_factor"]
            )
            purpose_analysis["display_value_of_time"] = purpose_analysis["value_of_time"]
            analysis_frames.append(purpose_analysis)

    income_parameters = pd.DataFrame(segment_parameter_rows)
    income_analysis = pd.concat(analysis_frames, ignore_index=True).sort_values(
        ["purpose", "occupancy", "household_income"]
    ).reset_index(drop=True)

    income_plot = income_analysis.loc[
        income_analysis["household_income"].le(plot_income_cap)
    ].copy()

    income_summary = (
        income_analysis.groupby(["purpose", "occupancy"], observed=True)
        .agg(
            choosers=("household_income", "size"),
            minimum_income=("household_income", "min"),
            median_income=("household_income", "median"),
            maximum_income=("household_income", "max"),
            median_cost_sensitivity=("cost_sensitivity_factor", "median"),
            median_value_of_time=("display_value_of_time", "median"),
        )
        .reset_index()
        .sort_values(["purpose", "occupancy"])
        .reset_index(drop=True)
    )

    time_ratio_rows: list[dict[str, Any]] = []
    for purpose_label, coefficient_suffix in time_ratio_segments.items():
        coef_ivt = get_segment_parameter("coef_ivt", coefficient_suffix)
        allow_missing = True
        time_ratio_rows.append(
            {
                "purpose": purpose_label,
                "coefficient_segment": coefficient_suffix,
                "coef_ivt": coef_ivt,
                "iwait_multiplier": ivt_ratio(
                    "coef_iwait",
                    coefficient_suffix,
                    coef_ivt,
                    allow_missing=allow_missing,
                ),
                "xwait_multiplier": ivt_ratio(
                    "coef_xwait",
                    coefficient_suffix,
                    coef_ivt,
                    allow_missing=allow_missing,
                ),
                "walk_access_multiplier": ivt_ratio(
                    "coef_wlk_acc",
                    coefficient_suffix,
                    coef_ivt,
                    allow_missing=allow_missing,
                ),
                "walk_aux_multiplier": ivt_ratio(
                    "coef_wlk_aux",
                    coefficient_suffix,
                    coef_ivt,
                    allow_missing=allow_missing,
                ),
                "walk_transfer_ivt_minutes": ivt_ratio(
                    "coef_xfers_wlktrn",
                    coefficient_suffix,
                    coef_ivt,
                    allow_missing=allow_missing,
                ),
                "pnr_transfer_ivt_minutes": ivt_ratio(
                    "coef_xfers_pnr",
                    coefficient_suffix,
                    coef_ivt,
                    allow_missing=allow_missing,
                ),
                "knr_transfer_ivt_minutes": ivt_ratio(
                    "coef_xfers_knr",
                    coefficient_suffix,
                    coef_ivt,
                    allow_missing=allow_missing,
                ),
            }
        )

    ivt_ratio_summary = pd.DataFrame(time_ratio_rows)
    return {
        "income_parameters": income_parameters,
        "income_analysis": income_analysis,
        "income_plot": income_plot,
        "income_summary": income_summary,
        "ivt_ratio_summary": ivt_ratio_summary,
    }


def plot_cost_sensitivity_by_income(
    income_plot: pd.DataFrame,
    *,
    purpose_order: list[str] = DEFAULT_PURPOSE_GROUP_ORDER,
    occupancy_factors: dict[str, float] | None = None,
    plot_income_cap: float = 300_000.0,
) -> Figure:
    """Create scatter plots of cost sensitivity versus household income by purpose."""
    if occupancy_factors is None:
        occupancy_factors = DEFAULT_OCCUPANCY_FACTORS

    income_formatter = FuncFormatter(lambda value, _: f"${value / 1_000:,.0f}k")
    figure, axes = plt.subplots(
        nrows=1,
        ncols=len(purpose_order),
        figsize=(18, 5),
        constrained_layout=True,
        sharex=False,
        sharey=True,
    )
    axes_list = list(axes.ravel()) if hasattr(axes, "ravel") else [axes]

    for axis, purpose_label in zip(axes_list, purpose_order):
        purpose_data = income_plot.loc[income_plot["purpose"].eq(purpose_label)]
        for occupancy_label in occupancy_factors:
            occupancy_data = purpose_data.loc[purpose_data["occupancy"].eq(occupancy_label)]
            axis.scatter(
                occupancy_data["household_income"],
                occupancy_data["cost_sensitivity_factor"],
                label=occupancy_label,
                s=12,
                alpha=0.25,
                edgecolors="none",
            )
        axis.set_title(purpose_label)
        axis.set_xlabel("Household income")
        axis.set_xlim(0, plot_income_cap)
        axis.grid(alpha=0.3)
        axis.xaxis.set_major_formatter(income_formatter)

    first_axis = axes_list[0]
    first_axis.set_ylabel("Cost sensitivity factor")
    last_axis = axes_list[-1]
    last_axis.legend(title="Occupancy")
    figure.suptitle("Chooser cost sensitivity by household income", y=1.02)
    return figure


def plot_value_of_time_by_income(
    income_plot: pd.DataFrame,
    *,
    purpose_order: list[str] = DEFAULT_PURPOSE_GROUP_ORDER,
    occupancy_factors: dict[str, float] | None = None,
    plot_income_cap: float = 300_000.0,
) -> Figure:
    """Create scatter plots of value of time versus household income by purpose."""
    if occupancy_factors is None:
        occupancy_factors = DEFAULT_OCCUPANCY_FACTORS

    income_formatter = FuncFormatter(lambda value, _: f"${value / 1_000:,.0f}k")
    vot_formatter = FuncFormatter(lambda value, _: f"${value:,.0f}")
    figure, axes = plt.subplots(
        nrows=1,
        ncols=len(purpose_order),
        figsize=(18, 5),
        constrained_layout=True,
        sharex=False,
        sharey=False,
    )
    axes_list = list(axes.ravel()) if hasattr(axes, "ravel") else [axes]

    for axis, purpose_label in zip(axes_list, purpose_order):
        purpose_data = income_plot.loc[income_plot["purpose"].eq(purpose_label)]
        for occupancy_label in occupancy_factors:
            occupancy_data = purpose_data.loc[purpose_data["occupancy"].eq(occupancy_label)]
            axis.scatter(
                occupancy_data["household_income"],
                occupancy_data["display_value_of_time"],
                label=occupancy_label,
                s=12,
                alpha=0.25,
                edgecolors="none",
            )
        axis.set_title(purpose_label)
        axis.set_xlabel("Household income")
        axis.set_xlim(0, plot_income_cap)
        axis.set_ylim(bottom=0)
        axis.grid(alpha=0.3)
        axis.xaxis.set_major_formatter(income_formatter)
        axis.yaxis.set_major_formatter(vot_formatter)

    first_axis = axes_list[0]
    first_axis.set_ylabel("Value of time ($/hour)")
    last_axis = axes_list[-1]
    last_axis.legend(title="Occupancy")
    figure.suptitle("Value of time by household income (time factor = 1)", y=1.02)
    return figure

