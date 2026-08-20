from __future__ import annotations

import io
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from flask import Response
from werkzeug.datastructures import FileStorage

import app as transfer
from desktop import TUNNEL_BINARY, MyTransferGUI, QuickTunnel, TransferServer


class ShareServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.original_paths = transfer.DATA_DIR, transfer.UPLOAD_DIR, transfer.DATABASE_PATH
        self.original_password = transfer.ADMIN_PASSWORD
        transfer.DATA_DIR = self.root / "data"
        transfer.UPLOAD_DIR = transfer.DATA_DIR / "uploads"
        transfer.DATABASE_PATH = transfer.DATA_DIR / "shares.json"
        transfer.ADMIN_PASSWORD = ""

    def tearDown(self) -> None:
        transfer.DATA_DIR, transfer.UPLOAD_DIR, transfer.DATABASE_PATH = self.original_paths
        transfer.ADMIN_PASSWORD = self.original_password
        self.temporary_directory.cleanup()

    def test_creates_a_three_day_share_and_downloads_it(self) -> None:
        source = self.root / "report.txt"
        source.write_bytes(b"file contents")

        share = transfer.create_share_from_path(source, "3d")

        self.assertEqual(share["original_name"], "report.txt")
        self.assertEqual(share["size"], len(b"file contents"))
        lifetime = datetime.fromisoformat(share["expires_at"]) - datetime.fromisoformat(share["created_at"])
        self.assertAlmostEqual(lifetime.total_seconds(), timedelta(days=3).total_seconds(), delta=2)
        response = transfer.app.test_client().get(f"/download/{share['token']}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, b"file contents")
        response.close()

    def test_only_three_or_seven_day_expiry_is_accepted(self) -> None:
        source = self.root / "report.txt"
        source.write_text("contents", encoding="utf-8")

        with self.assertRaises(ValueError):
            transfer.create_share_from_path(source, "1d")
        self.assertIsNotNone(transfer.create_share_from_path(source, "7d"))

    def test_web_upload_preserves_filename_and_rejects_other_expiry(self) -> None:
        client = transfer.app.test_client()
        response = client.post(
            "/shares",
            data={"file": (io.BytesIO(b"contents"), "my report.txt"), "expires": "3d"},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(transfer.load_shares()[0]["original_name"], "my_report.txt")
        response = client.post(
            "/shares",
            data={"file": (io.BytesIO(b"contents"), "other.txt"), "expires": "1d"},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 400)

    def test_corrupt_metadata_is_not_replaced_by_a_new_share(self) -> None:
        transfer.initialise_storage()
        transfer.DATABASE_PATH.write_text("{not valid json", encoding="utf-8")
        source = self.root / "report.txt"
        source.write_text("contents", encoding="utf-8")

        with self.assertRaises(transfer.ShareDatabaseError):
            transfer.create_share_from_path(source, "3d")

        self.assertEqual(transfer.DATABASE_PATH.read_text(encoding="utf-8"), "{not valid json")
        self.assertEqual(list(transfer.UPLOAD_DIR.iterdir()), [])
        self.assertEqual(transfer.app.test_client().get("/").status_code, 503)

    def test_failed_web_upload_cleans_its_temporary_file(self) -> None:
        client = transfer.app.test_client()
        with patch.object(FileStorage, "save", side_effect=OSError("disk full")):
            response = client.post(
                "/shares",
                data={"file": (io.BytesIO(b"contents"), "report.txt"), "expires": "3d"},
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(list(transfer.UPLOAD_DIR.glob(".incoming_*")), [])
        self.assertEqual(transfer.load_shares(), [])

    def test_dashboard_can_be_password_protected(self) -> None:
        transfer.ADMIN_PASSWORD = "test-password"
        client = transfer.app.test_client()
        self.assertEqual(client.get("/").status_code, 302)
        self.assertEqual(client.post("/login", data={"password": "test-password"}).status_code, 302)
        self.assertEqual(client.get("/").status_code, 200)

    def test_revoke_immediately_removes_file_metadata_and_link(self) -> None:
        source = self.root / "private.txt"
        source.write_text("private", encoding="utf-8")
        share = transfer.create_share_from_path(source, "3d")
        stored_path = transfer.UPLOAD_DIR / share["stored_name"]

        response = transfer.app.test_client().post(f"/shares/{share['id']}/revoke")

        self.assertEqual(response.status_code, 302)
        self.assertFalse(stored_path.exists())
        self.assertEqual(transfer.load_shares(), [])
        self.assertEqual(transfer.app.test_client().get(f"/download/{share['token']}").status_code, 404)

    def test_failed_revoke_preserves_live_share_for_retry(self) -> None:
        source = self.root / "busy.txt"
        source.write_text("busy", encoding="utf-8")
        share = transfer.create_share_from_path(source, "3d")

        with (
            patch.object(Path, "unlink", side_effect=PermissionError("file is busy")),
            self.assertRaises(PermissionError),
        ):
            transfer.delete_share(share["id"])

        self.assertEqual(transfer.load_shares()[0]["id"], share["id"])
        response = transfer.app.test_client().get(f"/download/{share['token']}")
        self.assertEqual(response.status_code, 200)
        response.close()

    def test_cleanup_removes_expired_entries_and_retries_failures(self) -> None:
        source = self.root / "expired.txt"
        source.write_text("expired", encoding="utf-8")
        share = transfer.create_share_from_path(source, "3d")
        shares = transfer.load_shares()
        shares[0]["expires_at"] = (transfer.utc_now() - timedelta(seconds=1)).isoformat()
        transfer.save_shares(shares)

        with patch.object(Path, "unlink", side_effect=PermissionError("file is busy")):
            failures = transfer.cleanup_expired_shares()
        self.assertEqual(len(failures), 1)
        self.assertEqual(transfer.load_shares()[0]["id"], share["id"])

        self.assertEqual(transfer.cleanup_expired_shares(), [])
        self.assertEqual(transfer.load_shares(), [])

    def test_concurrent_share_creation_does_not_lose_metadata(self) -> None:
        source = self.root / "parallel.txt"
        source.write_text("parallel", encoding="utf-8")

        with ThreadPoolExecutor(max_workers=6) as executor:
            shares = list(executor.map(lambda _: transfer.create_share_from_path(source, "3d"), range(12)))

        self.assertEqual(len(transfer.load_shares()), 12)
        self.assertEqual(len({share["id"] for share in shares}), 12)

    def test_concurrent_downloads_do_not_lose_counters(self) -> None:
        source = self.root / "popular.txt"
        source.write_text("popular", encoding="utf-8")
        share = transfer.create_share_from_path(source, "3d")

        def download_once(_: int) -> int:
            response = transfer.app.test_client().get(f"/download/{share['token']}")
            try:
                return response.status_code
            finally:
                response.close()

        with ThreadPoolExecutor(max_workers=8) as executor:
            statuses = list(executor.map(download_once, range(20)))

        self.assertEqual(statuses, [200] * 20)
        self.assertEqual(transfer.load_shares()[0]["downloads"], 20)

    def test_download_opens_the_file_before_handing_it_to_flask(self) -> None:
        source = self.root / "report.txt"
        source.write_bytes(b"file contents")
        share = transfer.create_share_from_path(source, "3d")

        def verify_open_file(file_handle, **_kwargs):
            self.assertFalse(file_handle.closed)
            self.assertEqual(file_handle.read(), b"file contents")
            return Response("ok")

        with patch.object(transfer, "send_file", side_effect=verify_open_file):
            response = transfer.app.test_client().get(f"/download/{share['token']}")

        self.assertEqual(response.status_code, 200)
        response.close()
        self.assertEqual(transfer.load_shares()[0]["downloads"], 1)


class DesktopHelpersTests(unittest.TestCase):
    def test_cloudflare_url_detection_and_bundled_component(self) -> None:
        self.assertTrue(TUNNEL_BINARY.is_file())
        self.assertEqual(
            QuickTunnel.extract_url("INF Your quick Tunnel has been created! Visit it at https://plain-star.trycloudflare.com"),
            "https://plain-star.trycloudflare.com",
        )
        self.assertIsNone(QuickTunnel.extract_url("Connecting to edge"))

    def test_server_can_use_an_available_dynamic_port(self) -> None:
        server = TransferServer(0)
        server.start()
        try:
            self.assertGreater(server.port, 0)
        finally:
            server.stop()
            server.join(timeout=2)
        self.assertFalse(server.is_alive())

    def test_tunnel_failure_details_survive_delayed_gui_callback(self) -> None:
        callbacks = []
        failures = []

        class FailedTunnel:
            @staticmethod
            def wait_for_url() -> str:
                raise RuntimeError("tunnel failed")

        class FakeRoot:
            @staticmethod
            def after(_delay: int, callback) -> None:
                callbacks.append(callback)

        gui = object.__new__(MyTransferGUI)
        gui.tunnel = FailedTunnel()
        gui.root = FakeRoot()
        gui.tunnel_failed = failures.append

        gui.await_public_url()
        callbacks[0]()

        self.assertEqual(failures, ["tunnel failed"])


if __name__ == "__main__":
    unittest.main()
