# Review walkthrough

Start `Start-Demo.bat`. Keep the terminal off the presentation screen because it contains temporary logins. Open **Launch Demo** and enter the reviewer credentials. Each of the first four buttons creates a distinct record, selects the left eye and calls the enrollment service. Use a fresh session when comparing with these expectations.

1. **Establish the gallery** with sample A. No earlier left-eye template should be available.
2. **Try a different pattern** with sample B. One comparison should finish above the threshold. In **Processing stages**, inspect the glare spot and masked band.
3. **Repeat sample A**. With two earlier templates, expect a potential duplicate for the first registration. Inspect the eight images and the ninth panel with the saved matching result. Only the most recent successful generated sample is linked to its result.
4. **Test low contrast**. The flat fixture should fail the quality gate. Open its record to inspect the failed attempt. No template is stored for it.
5. **Investigate** the current alert. Compare both IDs, the left eye, distance, cutoff and rotation. Choose **Under review** and enter a fictional note such as “Repeated synthetic texture. Compare the two application references.” Save and confirm. Inspect **Audit history** and **Overview**. You may dismiss, escalate or refer the case for follow-up. Neither registration changes.
6. Sign out with the exit icon. Sign in as `viewer`. Open **Guided demo** and **Check my access**. The API should refuse intake with 403. Open **Investigations** to verify read-only access. The temporary `admin` account can also show officer management and deletion history.

![Completed intake scenarios](docs/screenshots/guide.png)

## Manual route

From **Registration**, submit the generated ID and choose **Open iris enrollment**. The saved ID should be selected. Choose an eye and generate A or B. Use **Process image** and inspect the comparison counts. Repeat with a new ID and the same eye to exercise the queue. Changing eye side creates a different candidate pool. Uploaded images never enter the visualization.

**Records** reopens enrollment history. Search investigations by synthetic voter ID, `A-1` for alert 1 or `E-3` for query enrollment 3. Superseded comparisons are available using the history checkbox. If a colleague changes a decision first, inspect the refreshed evidence before saving your draft. Reloading signs you out and clears the guided step counter. Database records remain until the terminal stops.

To restart, press Ctrl+C in the launch window and run `Start-Demo.bat` again. The previous URL and credentials are session-specific. Guided trial buttons are unavailable in PostgreSQL development mode.
