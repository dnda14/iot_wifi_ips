
import csv
import json
from pathlib import Path

from perception.catalog import DEVICES, ROUTERS
from processing.ingestion import load

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "datos"
OUTPUT_DIR = ROOT / "resultados"


def main():

    OUTPUT_DIR.mkdir(exist_ok=True)

    # 1. Leer y procesar las mediciones
    profiles = load(DATA_DIR)

    if not profiles:
        print("No se encontraron mediciones validas.")
        return

    # 2. Exportar caracteristicas tecnicas
    with open(
        OUTPUT_DIR / "dispositivos.json",
        "w",
        encoding="utf-8"
    ) as f:
        json.dump(DEVICES, f, indent=4, ensure_ascii=False)

    # 3. Construir perfiles estadisticos
    rows = []
    vectors = []

    for (device, point), routers in sorted(profiles.items()):

        vector = {
            "dispositivo": device,
            "ubicacion": point
        }

        for router, stats in sorted(routers.items()):

            rows.append({
                "dispositivo": device,
                "ubicacion": point,
                "router": f"S{router}",
                "media": stats["mean"],
                "varianza": stats["var"],
                "muestras": stats["n"],
                "deteccion": stats["q"]
            })

            vector[f"S{router}_media"] = stats["mean"]
            vector[f"S{router}_varianza"] = stats["var"]
            vector[f"S{router}_deteccion"] = stats["q"]
            vector[f"S{router}_muestras"] = stats["n"]

        vectors.append(vector)

    # 4. Exportar estadisticas por router
    with open(
        OUTPUT_DIR / "perfiles_estadisticos.csv",
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as f:
        writer = csv.DictWriter(
            f, fieldnames=list(rows[0].keys())
        )
        writer.writeheader()
        writer.writerows(rows)

    # 5. Exportar vectores de 28 caracteristicas
    with open(
        OUTPUT_DIR / "vectores_wifi.csv",
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as f:
        writer = csv.DictWriter(
            f, fieldnames=list(vectors[0].keys())
        )
        writer.writeheader()
        writer.writerows(vectors)

    print("Procesamiento finalizado")
    print("Dispositivos registrados:", len(DEVICES))
    print("Routers registrados:", len(ROUTERS))
    print("Perfiles espaciales:", len(profiles))
    print("Perfiles por router:", len(rows))
    print("Resultados guardados en:", OUTPUT_DIR)


if __name__ == "__main__":
    main()
