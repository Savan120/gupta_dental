"""Build private backups and upload verified artifacts to Drive."""

import hashlib
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile

import frappe
from frappe.utils import now, now_datetime
from frappe.utils.backups import new_backup
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from gupta_dental.services import drive_oauth as oauth

RUN = "Dental Drive Backup"


def check_scope(format):
    if format != "zip" or not (
        frappe.conf.get("dental_drive_allow_site_backup")
        and frappe.conf.get("dental_drive_archive_passphrase")
    ):
        frappe.throw("Enable dedicated site backup and configure an archive passphrase.")


def run_backup(name):
    row = frappe.get_doc(RUN, name)
    if row.state != "queued":
        return
    _progress(name, state="running", percent=5, step="Copying records", started_on=now())
    try:
        check_scope(row.format)
        settings = frappe.get_single(oauth.SETTINGS)
        if row.folder_id != settings.folder_id:
            raise ValueError("Connection changed.")
        private = Path(frappe.get_site_path("private"))
        last_size = frappe.db.get_value(RUN, {"state": "done", "format": row.format}, "size",
                                        order_by="finished_on desc") or 0
        if shutil.disk_usage(private).free < max(100 * 1024**2, last_size * 3):
            _progress(name, state="failed", finished_on=now(), error="Free more server disk space and retry.")
            return
        with TemporaryDirectory(dir=private, prefix="dental-drive-") as directory:
            target = _build(Path(directory), row, settings.photos)
            _progress(name, percent=45, step="Uploading backup")
            with oauth.client_for_token(oauth.refresh_token()) as drive:
                dated_folder = _create_run_folder(drive, row.folder_id, name, now_datetime())
                uploaded = _upload(drive, target, dated_folder, name)
                _progress(name, state="done", percent=100, step="Complete", finished_on=now(),
                          size=target.stat().st_size, file_id=uploaded["id"])
                _prune(drive, row.folder_id, settings.keep)
    except Exception as exc:
        if frappe.db.get_value(RUN, name, "state") == "done":
            frappe.logger("dental_drive").warning("Backup retention failed for %s (%s)", name, type(exc).__name__)
            return
        if oauth.expired(exc):
            if frappe.db.get_single_value(oauth.SETTINGS, "folder_id") == row.folder_id:
                oauth.clear_connection(oauth.EXPIRED)
            message = oauth.EXPIRED
        elif isinstance(exc, HttpError) and exc.resp.status == 403 and b"storageQuotaExceeded" in exc.content:
            message = "Google Drive is full. Free some space or keep fewer backups."
        else:
            message = "Backup failed. Check the server configuration and try again."
        _progress(name, state="failed", error=message, finished_on=now(), step="Failed")
        frappe.logger("dental_drive").warning("Backup %s failed (%s)", name, type(exc).__name__)


def _build(directory, row, photos):
    backup = new_backup(backup_path=str(directory), ignore_files=not photos, compress=True, force=True)
    archive = directory / f"dental-site-{row.name}.zip"
    sources = [backup.backup_path_db, backup.backup_path_conf]
    if photos:
        sources.extend([backup.backup_path_files, backup.backup_path_private_files])
    with ZipFile(archive, "w", compression=ZIP_STORED) as output:
        for source in map(Path, sources):
            if not source.is_file() or not source.stat().st_size:
                raise ValueError("Backup file is missing.")
            output.write(source, source.name)
    encrypted = archive.with_suffix(".zip.gpg")
    passphrase = frappe.conf.dental_drive_archive_passphrase
    if not isinstance(passphrase, str) or len(passphrase) < 24 or any(c in passphrase for c in "\r\n"):
        raise ValueError("Invalid archive passphrase.")
    subprocess.run(
        ["gpg", "--homedir", str(directory), "--batch", "--pinentry-mode", "loopback", "--passphrase-fd", "0",
         "--symmetric", "--cipher-algo", "AES256", "--output", str(encrypted), str(archive)],
        input=passphrase.encode() + b"\n", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        check=True, timeout=1800,
    )
    return encrypted


def _create_run_folder(drive, root_id, run, started_on):
    files = drive.files()
    root = files.get(fileId=root_id, fields="name").execute(num_retries=2)
    if root["name"] != oauth.FOLDER:
        files.update(fileId=root_id, body={"name": oauth.FOLDER}, fields="id").execute(num_retries=2)
    return files.create(
        body={
            "name": f"{started_on:%Y-%m-%d %H-%M-%S} - {run}",
            "mimeType": "application/vnd.google-apps.folder",
            "parents": [root_id],
        },
        fields="id",
    ).execute()["id"]


def _upload(drive, path, folder, run):
    with path.open("rb") as content:
        checksum = hashlib.file_digest(content, "md5", _bufsize=1024 * 1024).hexdigest()
    upload = drive.files().create(
        body={"name": path.name, "parents": [folder]},
        media_body=MediaFileUpload(str(path), chunksize=8 * 1024**2, resumable=True),
        fields="id,size,md5Checksum",
    )
    response = None
    while response is None:
        progress, response = upload.next_chunk(num_retries=4)
        if progress:
            _progress(run, percent=min(95, 45 + int(50 * progress.progress())))
    verified = drive.files().get(fileId=response["id"], fields="size,md5Checksum").execute(num_retries=3)
    if str(verified.get("size")) != str(path.stat().st_size) or verified.get("md5Checksum") != checksum:
        raise ValueError("Drive checksum or size mismatch.")
    return response


def _prune(drive, folder, keep):
    rows = frappe.get_all(RUN, filters={"folder_id": folder, "state": "done", "deleted": 0},
                          fields=["name", "file_id"], order_by="finished_on desc, name desc")
    for row in rows[min(30, max(1, keep or 3)):]:
        try:
            drive.files().delete(fileId=row.file_id).execute(num_retries=2)
        except HttpError as exc:
            if exc.resp.status != 404:
                raise
        _progress(row.name, deleted=1)


def _progress(name, **values):
    frappe.db.set_value(RUN, name, values)
    frappe.db.commit()
