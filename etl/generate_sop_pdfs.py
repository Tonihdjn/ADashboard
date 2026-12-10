"""Generate 3 dummy SOP PDFs into data/sop (needs: pip install fpdf2)."""
from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

OUT = Path(__file__).resolve().parent.parent / "data" / "sop"

DOCS = {
    "SOP-01_Cashier_Service_and_Transactions.pdf": (
        "SOP: Cashier Service and Transactions",
        [
            ("1. Purpose", "Ensure every transaction at the cafe is recorded accurately, quickly, and politely."),
            ("2. Scope", "Applies to all cashiers handling Dine-in, Take Away, and Online sales."),
            ("3. Transaction Procedure", [
                "Greet the customer within 5 seconds of arriving at the counter.",
                "Enter the order in the POS system, then read it back to the customer.",
                "State the total and ask for the payment method: Cash, QRIS, or Debit.",
                "Print a receipt with a unique number in the format INV-YYYYMM-NNNN and hand it to the customer.",
                "A receipt number must never be edited or deleted after the transaction is completed.",
            ]),
            ("4. Payments", [
                "Cash: count the money in front of the customer and check that the notes are genuine.",
                "QRIS: confirm the payment notification succeeded before the order is prepared.",
                "Cashless payments must not carry any surcharge for the customer.",
            ]),
            ("5. Cancellations and Refunds", [
                "A cashier may approve a cancellation before the food or drink is prepared.",
                "A refund after preparation must be approved by the Supervisor and logged in the refund book.",
                "Refunds are allowed within 24 hours of the transaction and require the receipt.",
            ]),
            ("6. Closing the Register", "Cashiers must reconcile cash and the POS report at the end of every shift. A discrepancy above IDR 50,000 must be reported to the Supervisor the same day."),
        ],
    ),
    "SOP-02_Hygiene_and_Food_Safety.pdf": (
        "SOP: Hygiene and Food Safety",
        [
            ("1. Purpose", "Keep work areas clean and the food and drinks served safe."),
            ("2. Personal Hygiene", [
                "Staff must wash hands with soap for at least 20 seconds before work, after using the toilet, and after handling trash.",
                "Wear a clean apron, hair cover, and gloves when preparing food.",
                "Staff who are sick (fever, flu, diarrhea) must not handle food and must inform the Supervisor.",
            ]),
            ("3. Ingredient Storage", [
                "Milk and dairy products are stored in the chiller at 0 to 4 degrees Celsius.",
                "Croissants and ready-to-eat food are stored covered and kept for at most 2 days after baking.",
                "Follow FIFO (first in, first out) and put an opening date label on every ingredient.",
                "Expired ingredients must be discarded and recorded on the disposal form.",
            ]),
            ("4. Cleaning Schedule", [
                "Tables and chairs are wiped every time a customer leaves.",
                "The espresso machine is backflushed at the end of every shift.",
                "Floors are mopped at least 3 times a day: morning, noon, and evening.",
                "Deep cleaning of the whole area is done every Monday before opening.",
            ]),
            ("5. Food Safety Incidents", "If a customer reports a food complaint (allergy, foreign object, unusual taste), stop serving the product, report to the Manager within 1 hour, and document the incident."),
        ],
    ),
    "SOP-03_Stock_and_Inventory_Management.pdf": (
        "SOP: Stock and Inventory Management",
        [
            ("1. Purpose", "Keep ingredients and products available without overstocking items that risk expiring."),
            ("2. Receiving Goods", [
                "Check quantity, packaging condition, and expiry date against the delivery note.",
                "Damaged or incorrect goods are rejected and noted on the receiving report.",
                "Received goods must be entered in the stock system within 1 hour.",
            ]),
            ("3. Stock Opname (Stock Count)", [
                "A daily stock count is done for key ingredients: coffee beans, milk, and bread.",
                "A full stock count of all items is done on the 1st of every month by two people.",
                "A stock variance above 3 percent must be investigated and reported to the Manager.",
            ]),
            ("4. Reordering", [
                "Reorder when stock reaches the reorder point, equal to 3 days of demand.",
                "Purchase orders above IDR 5,000,000 require Manager approval.",
                "The main supplier must be contacted by 2:00 PM for next-day delivery.",
            ]),
            ("5. Damaged Goods and Waste", "Damaged, spilled, or expired products are recorded as waste with the reason and the staff name. The waste target is at most 2 percent of total monthly ingredient purchases."),
        ],
    ),
}

def build(path: Path, title: str, sections: list) -> None:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.multi_cell(0, 9, title, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 6, "Internal document | Version 1.0 | Effective: 1 January 2026", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    for heading, body in sections:
        pdf.set_font("Helvetica", "B", 12)
        pdf.multi_cell(0, 7, heading, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 11)
        items = body if isinstance(body, list) else [body]
        for item in items:
            text = f"- {item}" if isinstance(body, list) else item
            pdf.multi_cell(0, 6, text, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
    pdf.output(str(path))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (title, sections) in DOCS.items():
        build(OUT / name, title, sections)
        print("Ditulis", OUT / name)
