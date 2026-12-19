import csv
import io


def ranking(entries):
    successful = sorted((e for e in entries if e["report"] is not None and not e["report"].get("review_reasons")),
                        key=lambda e: -e["report"]["match_score"])
    rows = []
    rank = 0
    previous = None
    for position, entry in enumerate(successful, 1):
        score = entry["report"]["match_score"]
        if score != previous:
            rank = position
        previous = score
        rows.append({"Rank": rank, "Upload": entry["position"] + 1,
                     "Resume": entry["filename"], "Match score": score})
    return rows


def ranking_csv(rows):
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=["Rank", "Upload", "Resume", "Match score"])
    writer.writeheader()
    for row in rows:
        name = row["Resume"]
        if name.lstrip().startswith(("=", "+", "-", "@")):
            name = "'" + name
        writer.writerow(row | {"Resume": name})
    return output.getvalue()
