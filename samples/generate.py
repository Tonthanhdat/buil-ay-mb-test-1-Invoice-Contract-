from pathlib import Path
import pymupdf


def invoice(rows, currency="USD", terms="Net 30", tax="0.0909", split=False):
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((50, 70), "INVOICE #INV-1042", fontsize=22)
        page.insert_text(
            (50, 110),
            f"Currency: {currency}\nTerms: {terms}\nTax Rate: {tax}",
            fontsize=14,
        )
        for n, row in enumerate(rows):
            if split and n == 1:
                page = pdf.new_page()
            y = 235 if split else 235 + 35 * n
            if n == 0 or split:
                page.insert_text(
                    (50, 200),
                    "Description                         Qty     Unit price     Gross worth",
                    fontname="cour",
                )
            page.insert_text((50, y), row, fontname="cour", fontsize=13)
        return pdf.tobytes()


if __name__ == "__main__":
    Path(__file__).with_name("invoice.pdf").write_bytes(
        invoice(
            [
                "PUMA Runner XR42 Blue         2     19.9880     39.98",
                "Lotto Classic Red             1     36.00       36.00",
            ],
            split=True,
        )
    )
