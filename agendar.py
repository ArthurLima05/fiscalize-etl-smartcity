from __future__ import annotations

import sys

from prefect import serve
from prefect.schedules import Cron

from src.flow import pipeline_flow

CIDADES = ["recife", "olinda", "jaboatao_dos_guararapes", "paulista"]
CRON_PADRAO = "0 8 * * *"
FUSO_HORARIO = "America/Recife"


def montar_deployments(cron: str = CRON_PADRAO):
    return [
        pipeline_flow.to_deployment(
            name=f"{cidade}-cron",
            schedules=[Cron(cron, timezone=FUSO_HORARIO)],
            parameters={"cidade": cidade},
            tags=["fiscalize", cidade],
        )
        for cidade in CIDADES
    ]


if __name__ == "__main__":
    cron = sys.argv[1] if len(sys.argv) > 1 else CRON_PADRAO
    print(f"Agendando {len(CIDADES)} cidades com cron '{cron}' ({FUSO_HORARIO}). Ctrl+C para parar.")
    serve(*montar_deployments(cron))
