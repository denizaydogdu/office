"""Damaged server records: found, told to the owner once, never guessed around.

An atomic write keeps a crash from leaving half a file, but a power cut, a full disk or a bad restore still can. A
record that is there but unreadable used to count as missing: a queued job took its values from the vault note, a
workflow stood still without a word and a parallel job was reported finished before its merge.

- A damaged job record: the queued or active job becomes `stuck` with a recovery card and one notice. Nothing is
  started, resumed or rebuilt from the note (records.ensure / update, launch.start_job, `office.py resume`).
- A damaged workflow or parallel state: one notice; its queued jobs stay queued (bin/dispatcher.py), no group report is
  written (bin/rapor.py). A file put back from a backup lets the group go on by itself.
- A file the system refuses to read for now is neither damaged nor missing: nothing is started or written from it, the
  next pass tries again.
"""
import os

import akis
import dil
import jobs
import model_secimi
import names
import paralel
import records
import sahip
import yurutucu

F, S = names.FM_KEYS, names.STATUS
SYSTEM_PREFIX = names.PREFIXES.SYSTEM


TOLD = "bozuk-bildirildi"  # in the group's state folder: the damaged file (its change time) the CEO was told about


def waits(durum_dir, job_name):
    """True when a queued job must not start: its record, or its group's state, is there but cannot be used."""
    if records.unusable(durum_dir, job_name):
        return True
    rec, R = records.load(durum_dir, job_name) or {}, names.RECORD_KEYS
    return bool(rec.get(R.WORKFLOW)) and akis.unusable(durum_dir, rec[R.WORKFLOW]) or \
        bool(rec.get(R.PARALLEL)) and paralel.unusable(durum_dir, rec[R.PARALLEL])


def scan(cfg, vault, durum_dir, ceo, now, log, cli=None):
    """One pass (each post office tick, before anything acts on a record). Returns the jobs it stopped. One job's or
    group's trouble never hides the others."""
    stopped = []
    errors = (OSError, ValueError, jobs.JobError, model_secimi.Refused)
    for note in jobs.list_jobs(vault, (jobs.QUEUED, jobs.ACTIVE)):
        if not records.damaged(durum_dir, note.name):
            continue
        try:
            # before the job lock: a wrapper books its result under it
            running = yurutucu.stop(durum_dir, note.name, cli, note.meta.get(F.SESSION) or "",
                                    [note.meta.get(F.SHORT_ID)])
            with jobs.locked(vault):
                job = jobs.find(vault, note.name)
                if job is None or job.meta.get(F.STATUS) not in (S.QUEUED,) + jobs.ACTIVE_STATUSES or \
                        (running != yurutucu.STOPPED and not records.damaged(durum_dir, note.name)):
                    continue  # a record that is whole again, unless its session was stopped: that job never stays "running"
                _stop(cfg, vault, job, ceo, now, running == yurutucu.STOPPED)
        except errors as e:
            log(f"{note.name}: damaged server record, not stopped yet: {type(e).__name__}: {e}")
            continue
        stopped.append(note.name)
        log(f"{note.name}: damaged server record; stopped")
    for group, path in sorted({**akis.damaged_groups(durum_dir), **paralel.damaged_groups(durum_dir)}.items()):
        try:
            _tell_group(cfg, group, path, ceo, log)
        except errors as e:
            log(f"{group}: damaged group state, not told yet: {type(e).__name__}: {e}")
    return stopped


def _tell_group(cfg, group, path, ceo, log):
    """One notice per damaged file: the sent log forgets old keys, the mark beside the file does not."""
    changed, mark = str(os.lstat(path).st_mtime_ns), os.path.join(os.path.dirname(path), TOLD)
    if os.path.isfile(mark):
        with open(mark, encoding="utf-8") as f:
            if f.read().strip() == changed:
                return
    if ceo.enqueue(SYSTEM_PREFIX + dil.t(
            "{grup} grubunun ofis kaydı bozuk; okunamıyor. Grubun yeni adımı başlamaz, raporu yazılmaz. {sahip_e} "
            "sor: grubun açık işleri iptal edilip iş yeniden mi eklensin, yoksa kayıt yedekten geri mi konsun?",
            cfg, grup=group, sahip_e=sahip.e(cfg)), f"bozuk-grup-{group}-{changed}") == "queued":
        log(f"{group}: damaged group state")
    jobs._write_atomic(mark, changed + "\n")


def _stop(cfg, vault, job, ceo, now, stopped=False):
    import ofis  # lazy: ofis imports the server's modules
    stem = jobs.stem(job.name)
    reason = dil.t("İşin ofis kaydı bozuk; okunamıyor. Çalışan oturumu durduruldu; klasörde yarım değişiklik olabilir. "
                   "İş sürdürülemez, gerekirse yeniden eklenir.", cfg) if stopped else \
        dil.t("İşin ofis kaydı bozuk; okunamıyor. Ofis bu işte hiçbir şeyi başlatmadı ve tekrar etmedi. Oturumu "
                   "hâlâ çalışıyor olabilir. İş sürdürülemez, gerekirse yeniden eklenir.", cfg)
    card = ofis.recovery_card(cfg, job, "damaged-record", reason, now)
    # the notice first: it is queued once by its key, so a crash in between repeats nothing and loses nothing
    ceo.enqueue(SYSTEM_PREFIX + dil.t(
        "{proje} işi takıldı: {what}. {nok} {sahip_e} bildir.", cfg, proje=job.meta.get(F.PROJECT, ""),
        what=f"{job.meta.get(F.TITLE) or stem} ({stem})", nok=f"{reason} [[{card[:-3]}]]", sahip_e=sahip.e(cfg)),
        f"bozuk-kayit-{stem}")
    jobs.update(vault, job.name, status=S.STUCK, add_decision=card, append_result=reason,
                fields={F.FINISHED: f"{now:%Y-%m-%dT%H:%M:%S}"}, expect=(S.QUEUED,) + jobs.ACTIVE_STATUSES)
