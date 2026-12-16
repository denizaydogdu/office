"""Who runs a job's work (owner decisions 2026-11-27 and 2026-12-07): one shared answer for every place that branches on
it, so a new executor never scatters checks through the post office.

    kind(rec) -> "dis" | "sdk" | "bg"

- "dis": the external coder (bin/dis_kodlayici.py) owns the job: from its start until a Claude session took it over
  (dis_durum claude). Its runs are opencode processes; no Claude transcript.
- "sdk": the API credit (bin/api_kredisi.py) owns the job's Claude session: started on it (sdk_durum set) and not handed
  to the subscription (abonelige_dondu). Its runs are bin/sdk_kosucu.py processes; the transcript is a normal Claude
  one (metered, limited), but there is no background session to resume through a channel or to stop by its id.
- "bg": a Claude Code background session on the subscription (resumed through bin/channel.py).
"""
import api_kredisi
import dis_kodlayici
import names
import records

DIS, SDK, BG = "dis", "sdk", "bg"


def kind(rec):
    rec = rec or {}
    if rec.get(dis_kodlayici.KEY) and rec.get(names.RECORD_KEYS.EXTERNAL_STATE) != dis_kodlayici.CLAUDE:
        return DIS
    if api_kredisi.aktif(rec):
        return SDK
    return BG


def of_job(durum_dir, job_name):
    """kind() of a job's server record ("bg" when it cannot be read)."""
    try:
        return kind(records.load(durum_dir, job_name))
    except (OSError, ValueError):
        return BG
