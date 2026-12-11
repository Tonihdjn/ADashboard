"""Generate SOP-04 and SOP-05 PDFs using PyMuPDF (fitz)."""
import fitz  # PyMuPDF

FONT = "helv"
FONT_BOLD = "hebo"

SOP_04 = {
    "title": "SOP: Staff Scheduling and Attendance",
    "sections": [
        ("1. Purpose",
         "Ensure adequate staffing at all times, maintain fair shift distribution, and provide "
         "a clear record of attendance for payroll and performance reviews."),
        ("2. Scope",
         "Applies to all full-time and part-time staff across all operational roles."),
        ("3. Schedule Creation",
         "- The Store Manager publishes the weekly schedule every Friday by 5:00 PM for the following week.\n"
         "- Schedules are posted on the staff notice board and shared via the team group chat.\n"
         "- Each shift is at least 6 hours; no staff member may be scheduled for more than 9 hours in a single shift.\n"
         "- A minimum of 30 minutes of break is required for any shift exceeding 6 hours.\n"
         "- Peak periods (weekends and public holidays) must have at least two senior staff members on each shift."),
        ("4. Shift Swap and Day-Off Requests",
         "- Shift swap requests must be submitted at least 48 hours in advance and require mutual consent from both staff members.\n"
         "- Day-off requests must be submitted via the scheduling form at least 5 working days before the requested date.\n"
         "- The Manager approves or denies requests within 24 hours of submission.\n"
         "- Emergency leave (same-day) must be communicated by phone call to the Manager, not by message alone."),
        ("5. Clock-In / Clock-Out",
         "- Staff must clock in through the attendance system within 5 minutes of their scheduled start time.\n"
         "- Arrivals more than 10 minutes late are recorded as Late and noted in the attendance log.\n"
         "- Three late arrivals within one calendar month trigger a formal counselling session with the Manager.\n"
         "- Clocking out more than 15 minutes before the shift end without prior approval is recorded as Early Departure.\n"
         "- Buddy-punching (clocking in on behalf of another employee) is a disciplinary offence."),
        ("6. Absent Without Notice (AWOL)",
         "Staff who fail to appear for a shift and do not contact the Manager before the shift starts are marked AWOL. "
         "Two AWOL incidents within three months may result in termination per the employment contract."),
        ("7. Overtime",
         "- Overtime beyond the scheduled shift requires prior written approval from the Manager.\n"
         "- Overtime pay follows the applicable labour-law rate and is included in the following month's payroll.\n"
         "- Staff may not self-authorise overtime."),
        ("8. Record Keeping",
         "Attendance records are retained for a minimum of two years and are made available to staff on request "
         "for the purpose of verifying their own records."),
    ]
}

SOP_05 = {
    "title": "SOP: Customer Complaint Handling",
    "sections": [
        ("1. Purpose",
         "Resolve customer complaints quickly, fairly, and consistently to protect the store's reputation "
         "and retain customer trust."),
        ("2. Scope",
         "Applies to all staff who receive complaints in person, by phone, by email, or through social media."),
        ("3. Receiving a Complaint",
         "- Listen to the customer without interrupting. Maintain a calm tone and open body language.\n"
         "- Acknowledge the problem: 'I understand, and I'm sorry to hear that.'\n"
         "- Never argue with or dismiss a customer's concern, even if the complaint seems unfounded.\n"
         "- Record the following information: customer name and contact, date of purchase, product or service involved, "
         "and a brief description of the complaint."),
        ("4. Classification",
         "Classify the complaint into one of three levels:\n"
         "- Level 1 (Minor): can be resolved by front-line staff on the spot "
         "(e.g., wrong item given, item not in bag). Target resolution: same visit.\n"
         "- Level 2 (Moderate): requires a replacement, refund, or further investigation "
         "(e.g., defective product, billing error). Target resolution: within 1 business day.\n"
         "- Level 3 (Serious): involves safety, significant financial loss, or reputational risk "
         "(e.g., allergic reaction, data privacy concern). Escalate to Manager immediately; "
         "target resolution: within 4 business hours."),
        ("5. Resolution Steps",
         "- Apologise sincerely and state what action will be taken.\n"
         "- For Level 1: replace the item or correct the error immediately.\n"
         "- For Level 2: offer a replacement, store credit, or refund (Manager approval required for refunds above IDR 200,000).\n"
         "- For Level 3: escalate to Manager; do not make promises to the customer before the Manager is briefed.\n"
         "- Confirm the resolution is acceptable to the customer before closing the case."),
        ("6. Documentation",
         "- Log every complaint in the Complaint Register: date, level, description, resolution, and staff name.\n"
         "- Level 2 and Level 3 complaints require a written summary emailed to the Manager within 2 hours of resolution.\n"
         "- The Manager reviews the Complaint Register weekly and identifies recurring issues."),
        ("7. Follow-Up",
         "- For Level 2 and Level 3 complaints, follow up with the customer within 3 business days "
         "to confirm satisfaction.\n"
         "- If the customer remains unsatisfied after the initial resolution, escalate to the Manager "
         "for a second review."),
        ("8. Continuous Improvement",
         "Complaint data is reviewed monthly in team meetings. Patterns that indicate a process or product "
         "issue are reported to the relevant department for corrective action."),
    ]
}


def build_pdf(sop: dict, out_path: str):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)  # A4

    margin_left = 50
    margin_right = 545
    y = 60

    # Title
    page.insert_text((margin_left, y), sop["title"], fontname=FONT_BOLD, fontsize=14)
    y += 20
    page.insert_text((margin_left, y), "Internal document | Version 1.0 | Effective: 1 January 2026",
                     fontname=FONT, fontsize=9)
    y += 28

    for heading, body in sop["sections"]:
        # section heading
        page.insert_text((margin_left, y), heading, fontname=FONT_BOLD, fontsize=11)
        y += 16

        # body — wrap manually at ~95 chars
        for raw_line in body.split("\n"):
            words = raw_line.split()
            current = ""
            for word in words:
                test = (current + " " + word).strip()
                if len(test) > 95:
                    page.insert_text((margin_left + (8 if raw_line.startswith("-") else 0), y),
                                     current, fontname=FONT, fontsize=10)
                    y += 14
                    if y > 790:
                        page = doc.new_page(width=595, height=842)
                        y = 60
                    current = word
                else:
                    current = test
            if current:
                page.insert_text((margin_left + (8 if raw_line.startswith("-") else 0), y),
                                 current, fontname=FONT, fontsize=10)
                y += 14
                if y > 790:
                    page = doc.new_page(width=595, height=842)
                    y = 60

        y += 10  # spacing between sections
        if y > 790:
            page = doc.new_page(width=595, height=842)
            y = 60

    doc.save(out_path)
    doc.close()
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    build_pdf(SOP_04, "data/sop/SOP-04_Staff_Scheduling_and_Attendance.pdf")
    build_pdf(SOP_05, "data/sop/SOP-05_Customer_Complaint_Handling.pdf")
