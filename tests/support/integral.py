"""Identificadores e leitura dos controles independentes do kit integral."""

import csv

BTG = "0bd0b05e-ce18-5105-bbe9-ddf16a79eff9"
NU = "926e3037-a685-553c-afa3-f7cb46ff8084"
ITAU = "9c721898-9ce0-50f1-bf85-05075557850b"
PAYMENTS = "pcm_reports_payments"


def control(kit, name):
    with (kit / "controle" / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))
