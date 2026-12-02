
import streamlit as st
import pandas as pd
from pathlib import Path
from datetime import datetime

from agent.report_agent import generate_shift_report


# --------------------------------------------------
# Page configuration
# --------------------------------------------------

st.set_page_config(
    page_title="Production Shift Report Agent",
    page_icon="ðŸ­",
    layout="wide"
)

st.title("ðŸ­ Production Shift Report Agent")

st.write(
    "Upload one or more shift production CSV files to generate an "
    "AI-powered production report. With two or more shifts, the latest "
    "shift is compared with the one before it."
)


# --------------------------------------------------
# File upload section
# --------------------------------------------------

def clear_result():
    """
    Forget the last report.
    """

    st.session_state.pop("result", None)


shift_files = st.file_uploader(
    "Upload Shift CSV Files (one or more)",
    type=["csv"],
    accept_multiple_files=True,
    key="shift_files",
    on_change=clear_result
)


# --------------------------------------------------
# Generate report button
# --------------------------------------------------

if st.button("Generate Shift Report", type="primary"):

    # Never show an older report next to a new attempt
    clear_result()

    if not shift_files:
        st.error("Please upload at least one CSV file.")

    else:

        try:

            # Read the uploaded files as plain text; the agent does the rest
            files = [
                (f.name, f.getvalue().decode("utf-8-sig"))
                for f in shift_files
            ]

            # Show progress
            with st.spinner(
                "Claude is reading, checking and analyzing the files..."
            ):

                result = generate_shift_report(files)

            if result["file_errors"]:

                st.error(
                    "The agent found problems in the files:\n\n"
                    + "\n".join(
                        f"- {problem}"
                        for problem in result["file_errors"]
                    )
                )

            else:

                timestamp = datetime.now().strftime(
                    "%Y%m%d_%H%M%S"
                )

                # Keep the result so it survives page reruns
                st.session_state["result"] = result
                st.session_state["file_name"] = (
                    f"shift_report_{timestamp}.md"
                )

                # Save report (once, when it is generated)
                reports_folder = Path("reports")
                reports_folder.mkdir(exist_ok=True)

                report_path = (
                    reports_folder /
                    st.session_state["file_name"]
                )

                report_path.write_text(
                    result["report"],
                    encoding="utf-8"
                )

        except Exception as e:

            st.error(f"Error generating report: {e}")


# --------------------------------------------------
# Results section (shown on every rerun)
# --------------------------------------------------

if "result" in st.session_state:

    result = st.session_state["result"]

    shifts = result["shifts"]
    current = shifts[-1]
    current_metrics = current["metrics"]
    anomalies = result["anomalies"]
    report = result["report"]

    # Display results
    st.success("Report generated successfully!")

    # KPI dashboard
    st.subheader(
        f"Current Shift KPIs ({current['shift_date']} {current['shift_name']})"
    )

    if result["comparison"] is None:
        st.caption("Only one shift was provided, so there is no comparison.")
    else:
        st.caption(f"Compared with {result['comparison']['previous_shift']}")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Units Produced",
        current_metrics["total_production"]
    )

    col2.metric(
        "Downtime",
        f"{current_metrics['total_downtime']} min"
    )

    col3.metric(
        "Defects",
        current_metrics["total_defects"]
    )

    col4.metric(
        "Machines",
        current_metrics["machine_count"]
    )

    # Display every shift when there are several
    if len(shifts) > 1:
        st.subheader("All Shifts")
        shift_df = pd.DataFrame([
            {
                "shift": f"{s['shift_date']} {s['shift_name']}",
                "units_produced": s["metrics"]["total_production"],
                "downtime_minutes": s["metrics"]["total_downtime"],
                "defects": s["metrics"]["total_defects"],
                "files": ", ".join(s["files"]),
            }
            for s in shifts
        ])

        st.dataframe(shift_df, width="stretch")

        trend = shift_df.set_index("shift")
        trend_cols = st.columns(3)
        trend_cols[0].caption("Units produced by shift")
        trend_cols[0].bar_chart(trend["units_produced"])
        trend_cols[1].caption("Downtime (min) by shift")
        trend_cols[1].bar_chart(trend["downtime_minutes"], color="#d9962b")
        trend_cols[2].caption("Defects by shift")
        trend_cols[2].bar_chart(trend["defects"], color="#cf6259")
    # Display line metrics
    st.subheader("Production by Line")

    line_df = pd.DataFrame(
        current_metrics["line_metrics"]
    )

    st.dataframe(
        line_df,
        width="stretch"
    )

    line_chart = line_df.set_index("line")[
        ["units_produced", "downtime_minutes", "defects"]
    ]

    chart_cols = st.columns(3)
    chart_cols[0].caption("Units produced by line")
    chart_cols[0].bar_chart(line_chart["units_produced"])
    chart_cols[1].caption("Downtime (min) by line")
    chart_cols[1].bar_chart(line_chart["downtime_minutes"], color="#d9962b")
    chart_cols[2].caption("Defects by line")
    chart_cols[2].bar_chart(line_chart["defects"], color="#cf6259")

    # Display anomalies
    st.subheader("Detected Anomalies")

    if anomalies:

        anomaly_df = pd.DataFrame(anomalies)

        st.dataframe(
            anomaly_df,
            width="stretch"
        )

    else:

        st.info("No anomalies detected.")

    # Display AI report
    st.subheader("AI-Generated Shift Report")

    st.markdown(report)

    # Download report
    st.download_button(
        label="Download Report",
        data=report,
        file_name=st.session_state["file_name"],
        mime="text/markdown"
    )
