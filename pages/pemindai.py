"""
Scan & Grading page — capture/upload on the left, results on the right.

Three input modes are supported: image upload, a single camera capture, and
Live Scan (a real-time camera stream handled by streamlit-webrtc).  The OMR
pipeline itself is unchanged; this module only arranges presentation and the
background worker that decides when a frame should be graded.
"""
import io
from datetime import datetime

import streamlit as st
from PIL import Image

from modules.buat_template import TemplateBuilder
from modules.alur_utama import OMRPipeline
from modules.tahap_01_proses_gambar import ImagePreprocessor
from modules.tahap_06_visualisasi import Visualizer
from modules.tahap_08_simpan_data import StorageManager
from modules.scan_kamera import LiveScanController, quick_marker_check
from modules import navigasi, tampilan

storage = StorageManager()
visualizer = Visualizer()

SOURCE_MODES = ("Unggah Gambar", "Kamera", "Live Scan")
LIVE_WEBRTC_KEY = "omr_live_scan"

STAGE_GROUPS = (
    ("1. Praproses Gambar", (
        ("1.1 Gambar Asli", "original"),
        ("1.2 Grayscale (Keabuan)", "gray"),
        ("1.3 Blur (Penghalusan)", "blur"),
        ("1.4 Ambang Biner", "threshold"),
        ("1.5 Tepi (Canny)", "edges"),
    )),
    ("2. Deteksi Kertas & Marker", (
        ("2.1 Kontur", "contours"),
        ("2.2 Kertas Terdeteksi", "paper"),
    )),
    ("3. Koreksi Perspektif", (
        ("3.1 Hasil Koreksi Miring", "warped"),
    )),
    ("4. Baca Jawaban & Anotasi", (
        ("4.1 Grid Bulatan", "grid"),
        ("4.2 Anotasi", "annotated"),
    )),
)

STAGE_LABELS = {
    "loading": "1. Memuat gambar",
    "preprocessing": "2. Praproses gambar",
    "paper_detection": "3. Deteksi kertas & marker",
    "perspective_correction": "4. Koreksi kemiringan",
    "thresholding": "5. Ambang biner",
    "bubble_mapping": "6. Pemetaan bulatan",
    "answer_recognition": "7. Membaca jawaban",
    "grading": "8. Menilai ujian",
    "annotation": "9. Membuat anotasi",
    "complete": "Selesai",
}

LIVE_STATUS_LABELS = {
    "idle": "Siaga",
    "no_sheet": "Mencari lembar",
    "detected": "Lembar terdeteksi",
    "skew": "Miring",
    "scanning": "Memproses",
    "success": "Selesai",
    "error": "Perlu perhatian",
}


def _friendly_error(msg: str) -> str:
    low = (msg or "").lower()
    if "heic" in low or "heif" in low:
        return "Format HEIC/HEIF dari HP tidak didukung. Simpan foto sebagai JPG lalu unggah ulang."
    if "marker" in low:
        return "Marker sudut tidak terdeteksi. Coba foto lebih tegak dan terang, serta pastikan keempat marker sudut terlihat."
    if "perspektif" in low:
        return "Koreksi perspektif gagal. Letakkan kertas lebih rata saat memotret."
    if "gambar" in low or "decode" in low or "memuat" in low:
        return "Gambar tidak dapat dibaca. Gunakan file JPG atau PNG yang valid."
    if "template" in low:
        return "Template tidak sesuai dengan lembar jawaban. Periksa template aktif."
    return "Pemrosesan belum berhasil. Gunakan foto yang terang, tajam, dan seluruh markernya terlihat."


def _skew_for_image(data) -> dict:
    """Cheap skew check used before the expensive OMR pipeline."""
    try:
        img = ImagePreprocessor().load_image(data)
        gate = quick_marker_check(img)
        return gate.skew if gate.ok else {}
    except Exception:
        return {}


def _quality_warnings(data) -> list:
    """Pre-flight quality warnings for uploaded images."""
    try:
        img = ImagePreprocessor().load_image(data)
        return list(ImagePreprocessor().check_image_quality(img).get("warnings", []))
    except Exception:
        return []


def _show_quality(data: bytes, cam_key: int):
    try:
        preprocessor = ImagePreprocessor()
        img = preprocessor.load_image(data)
        quality = preprocessor.check_image_quality(img)
    except Exception:
        return

    warnings = quality.get("warnings", [])
    w, h = quality.get("resolution", (0, 0))
    if warnings:
        detail = " · ".join(str(x).rstrip(".") for x in warnings)
        st.warning("Perbaiki foto sebelum memproses: " + detail + ".")
    else:
        st.success(f"Kualitas foto baik ({w}×{h}, ketajaman {quality.get('blur_score', 0):.0f}).")

    if st.button("Ambil Ulang", key=f"retake_{cam_key}"):
        st.session_state["cam_key"] = cam_key + 1
        st.rerun()


def _template_switcher(tmpl_dict: dict):
    """Ganti template aktif tanpa meninggalkan halaman pindai."""
    builder = TemplateBuilder()
    items = builder.list_templates()
    current_id = str(tmpl_dict.get("id", ""))
    options = ["__current__", "__default__"]
    labels = {
        "__current__": f"{tmpl_dict.get('title', '—')} (aktif)",
        "__default__": "Muat Template Default",
    }
    for item in items:
        key = f"file:{item['id']}"
        if item["id"] == current_id:
            continue
        options.append(key)
        labels[key] = f"{item['title']} · {item['num_questions']} soal"

    picked = st.selectbox(
        "Ganti template", options, format_func=lambda k: labels[k],
        key="scanner_template_switch",
    )
    if picked == "__current__":
        return

    try:
        if picked == "__default__":
            obj = builder.get_default_template()
            try:
                builder.export_to_json(obj)
            except Exception:
                pass
        else:
            wanted = picked.split(":", 1)[1]
            path = next(i["filepath"] for i in items if i["id"] == wanted)
            obj = builder.import_from_json(path)
    except Exception as exc:
        st.error(f"Gagal memuat template: {exc}")
        return

    old = st.session_state.get("last_grading_template")
    if st.session_state.get("grading_results") and old and old != obj.title:
        st.session_state["template_switch_notice"] = (
            f"Hasil sebelumnya memakai template {old}. "
            f"Pindai berikutnya memakai {obj.title}."
        )
    navigasi.activate_template(obj)
    st.session_state.pop("scanner_template_switch", None)
    st.rerun()


def _run_one(img_source, filename: str, tmpl, full_viz: bool) -> dict:
    pipeline = OMRPipeline(tmpl, fill_threshold=None)
    result = pipeline.process(img_source, full_visualization=full_viz)
    if not (result.success and result.grading_result):
        reason = _friendly_error(result.error_message or "Pemrosesan gagal.")
        summary = _fail_summary(tmpl.title, filename, reason, status="needs_review")
        summary["warnings"] = result.warnings
        summary["stage_reached"] = result.stage_reached
        nq = int(getattr(tmpl, "num_questions", 0) or 0)
        summary["total_questions"] = nq
        summary["uncertain"] = nq
        summary["question_results"] = [{
            "question_num": q,
            "correct_answer": (getattr(tmpl, "answer_key", {}) or {}).get(str(q), "—"),
            "student_answer": None,
            "is_correct": False,
            "status": "uncertain",
            "confidence": 0.0,
            "manually_corrected": False,
            "original_answer": None,
        } for q in range(1, nq + 1)]
        return {"summary": summary, "annotated_png": None, "viz": {}}
    gr = result.grading_result
    ann_png = visualizer.image_to_bytes(result.annotated, "PNG") if result.annotated is not None else None
    summary = {
        "exam_title": gr.exam_title, "total_questions": gr.total_questions,
        "correct": gr.correct, "incorrect": gr.incorrect, "blank": gr.blank,
        "multiple": gr.multiple, "uncertain": gr.uncertain,
        "score": gr.score, "percentage": gr.percentage, "processing_status": "success",
        "source_file": filename, "timestamp": datetime.now().isoformat(), "warnings": result.warnings,
        "question_results": [{
            "question_num": qr.question_num, "correct_answer": qr.correct_answer,
            "student_answer": qr.student_answer, "is_correct": qr.is_correct,
            "status": qr.status, "confidence": qr.confidence,
            "manually_corrected": qr.manually_corrected, "original_answer": qr.original_answer,
        } for qr in gr.question_results],
    }
    if ann_png:
        summary["annotated_image_bytes"] = ann_png
    viz = {}
    if full_viz:
        warped_show = result.warped_color if result.warped_color is not None else result.warped
        for name, im in [
            ("original", result.original), ("gray", result.gray), ("blur", result.blurred),
            ("edges", result.edges), ("contours", result.contours_img),
            ("paper", result.paper_detected_img), ("warped", warped_show),
            ("threshold", result.threshold_img), ("grid", result.bubble_grid_img),
            ("annotated", result.annotated),
        ]:
            if im is not None:
                try:
                    viz[name] = visualizer.image_to_bytes(im, "PNG")
                except Exception:
                    pass
        summary["viz_stages"] = viz
    return {"summary": summary, "annotated_png": ann_png, "viz": viz}


def _fail_summary(title, filename, msg, status="failed"):
    return {
        "exam_title": title, "source_file": filename,
        "processing_status": status, "error_message": msg,
        "timestamp": datetime.now().isoformat(), "correct": 0, "incorrect": 0,
        "blank": 0, "multiple": 0, "uncertain": 0, "score": 0,
        "percentage": 0, "total_questions": 0, "question_results": [], "warnings": [],
    }


def _commit_output(out: dict, tmpl, source_bytes: bytes = None) -> None:
    """Add one grading output to the current session and save its source image."""
    summary = out.get("summary", {}) or {}
    st.session_state.setdefault("grading_results", []).append(summary)
    # Keep raw JPEG bytes out of session state / JSON exports.
    stored_out = {k: v for k, v in out.items() if k != "source_bytes"}
    st.session_state.setdefault("last_scan_outputs", []).append(stored_out)
    st.session_state["last_grading_template"] = tmpl.title
    raw = source_bytes if source_bytes is not None else out.get("source_bytes")
    if raw:
        try:
            storage.save_scan_image(raw, summary.get("source_file", "scan"))
        except Exception:
            pass
    if st.session_state.get("simpan_tahap") and out.get("viz"):
        try:
            summary["stage_folder"] = storage.save_stage_images(
                out["viz"], summary.get("source_file", "scan")
            )
        except Exception:
            pass


def _process_batch(file_items, tmpl, full_viz: bool):
    if not file_items:
        st.warning("Pilih gambar terlebih dahulu.")
        return
    prog = st.progress(0)
    status = st.empty()
    ok = fail = review = 0
    for i, (name, data) in enumerate(file_items):
        status.write(f"Memproses {i + 1}/{len(file_items)}: **{name}**")
        try:
            out = _run_one(data, name, tmpl, full_viz)
            summary = out["summary"]
            _commit_output(out, tmpl, data)
            proc_status = summary.get("processing_status")
            if proc_status == "success":
                ok += 1
                if summary.get("uncertain", 0) or summary.get("multiple", 0):
                    review += 1
            elif proc_status == "needs_review":
                review += 1
            else:
                fail += 1
        except Exception as exc:
            fail += 1
            summary = _fail_summary(tmpl.title, name, str(exc))
            out = {"summary": summary, "annotated_png": None, "viz": {}}
            _commit_output(out, tmpl, data)
        prog.progress((i + 1) / len(file_items))
    status.empty()
    st.success(f"Selesai. Berhasil: {ok} · Gagal: {fail} · Perlu tinjau: {review}")


def _render_upload(tmpl):
    files = st.file_uploader(
        "Pilih gambar", type=["jpg", "jpeg", "png", "webp", "bmp", "tiff"],
        accept_multiple_files=True, key="scanner_upload",
    )
    file_items = []
    for f in files or []:
        try:
            raw = f.getvalue()
        except Exception:
            try:
                raw = f.read()
            except Exception:
                raw = b""
        if raw:
            file_items.append((getattr(f, "name", "upload"), raw))
    if not file_items:
        st.info("Belum ada file dipilih.")
        return

    severe = []
    moderate = []
    for name, raw in file_items:
        sk = _skew_for_image(raw)
        if sk.get("level") == "severe":
            severe.append(f"{name} ({sk['deviation']:.0f}°)")
        elif sk.get("level") == "moderate":
            moderate.append(f"{name} ({sk['deviation']:.0f}°)")
    if severe:
        st.error("Foto terlalu miring dari samping: " + ", ".join(severe) + ". Ambil ulang lebih tegak.")
        force = st.checkbox("Paksa tetap proses foto miring", value=False, key="force_skew_upload")
        if not force:
            st.info("Proses ditahan. Ganti foto atau centang paksa bila tetap ingin memproses.")
    if moderate and not severe:
        st.warning("Foto agak miring: " + ", ".join(moderate) + ". Hasil mungkin kurang akurat.")

    quality_warnings = []
    for _, raw in file_items:
        for warning in _quality_warnings(raw):
            if warning not in quality_warnings:
                quality_warnings.append(warning)
    for warning in quality_warnings:
        st.warning("Kualitas foto: " + warning.rstrip(".") + ".")

    st.write(f"{len(file_items)} file siap diproses.")
    with st.expander("Pratinjau", expanded=len(file_items) <= 4):
        cols = st.columns(min(len(file_items), 3))
        for i, (name, raw) in enumerate(file_items):
            try:
                cols[i % 3].image(Image.open(io.BytesIO(raw)), caption=name, width="stretch")
            except Exception:
                cols[i % 3].warning(f"Pratinjau gagal: {name}")
    allow_process = True
    if severe:
        allow_process = bool(st.session_state.get("force_skew_upload", False))
    if allow_process and st.button(
        f"Proses Pindai ({len(file_items)} file)", type="primary", key="btn_proc"
    ):
        _process_batch(file_items, tmpl, True)
    if st.button("Hapus Hasil Sesi", key="btn_clr"):
        st.session_state["grading_results"] = []
        st.session_state["last_scan_outputs"] = []
        st.rerun()


def _render_camera(tmpl):
    st.markdown(
        """
        <div class="omr-panel">
          <b>Panduan foto</b>
          <ul class="omr-muted" style="margin:8px 0 0 18px; padding:0;">
            <li>Kertas mengisi frame; keempat marker sudut terlihat.</li>
            <li>Cahaya terang tanpa silau, fokus, dan tahan perangkat tetap.</li>
            <li>Isi bulatan gelap dan penuh.</li>
          </ul>
        </div>
        """,
        unsafe_allow_html=True,
    )
    cam_key = st.session_state.get("cam_key", 0)
    cam = st.camera_input("Ambil foto", key=f"cam_input_{cam_key}")
    if cam is not None:
        data = cam.getvalue()
        _show_quality(data, cam_key)
        st.image(data, caption="Foto", width="stretch")
        sk = _skew_for_image(data)
        allow = True
        if sk.get("level") == "severe":
            st.error(
                f"Foto terlalu miring dari samping (deviasi {sk['deviation']:.0f}°). "
                "Ambil ulang lebih tegak."
            )
            force = st.checkbox("Paksa tetap proses foto miring", value=False, key="force_skew_cam")
            allow = bool(force)
        elif sk.get("level") == "moderate":
            st.warning(f"Foto agak miring (deviasi {sk['deviation']:.0f}°); hasil mungkin kurang akurat.")
        if allow and st.button("Proses Pindai", type="primary", key="btn_cam"):
            _process_batch([("camera.jpg", data)], tmpl, True)


def _get_live_controller(tmpl, tmpl_dict) -> LiveScanController:
    controller = st.session_state.get("live_scan_controller")
    if controller is None:
        controller = LiveScanController()
        st.session_state["live_scan_controller"] = controller
    controller.set_context(
        template=tmpl,
        template_id=str(tmpl_dict.get("id") or tmpl.title),
        runner=lambda frame, name: _run_one(frame, name, tmpl, False),
    )
    return controller


def _render_live_input(tmpl, tmpl_dict):
    controller = _get_live_controller(tmpl, tmpl_dict)

    auto = st.toggle(
        "Pindai otomatis per lembar",
        value=bool(st.session_state.get("live_auto", True)),
        key="live_auto",
    )
    controller.set_auto(auto)
    interval = st.slider(
        "Jeda minimal antar scan (detik)",
        min_value=2, max_value=10,
        value=int(st.session_state.get("live_min_interval", 3)),
        key="live_min_interval",
    )
    controller.set_min_interval(interval)

    st.markdown(
        """
        <div class="omr-panel">
          <b>Panduan Live Scan</b>
          <ul class="omr-muted" style="margin:8px 0 0 18px; padding:0;">
            <li>Klik <b>START</b>, lalu arahkan kamera ke lembar jawaban.</li>
            <li>Tahan lembar ±1 detik setelah keempat marker terlihat.</li>
            <li>Angkat lembar untuk memindai lembar berikutnya.</li>
            <li><b>Scan Sekarang</b> melewati tunggu 1 detik, tetapi marker tetap harus terlihat.</li>
          </ul>
        </div>
        """,
        unsafe_allow_html=True,
    )

    try:
        import av
        from streamlit_webrtc import WebRtcMode, webrtc_streamer
    except ImportError as exc:
        st.error("Live Scan membutuhkan paket `streamlit-webrtc`. Jalankan: pip install -r requirements.txt")
        st.caption(f"Detail: {exc}")
        st.info("Mode Unggah Gambar dan Kamera tetap dapat digunakan.")
        return

    def on_frame(frame):
        img = frame.to_ndarray(format="bgr24")
        controller.push_frame(img)
        preview = controller.preview(img)
        return av.VideoFrame.from_ndarray(preview, format="bgr24")

    ctx = webrtc_streamer(
        key=LIVE_WEBRTC_KEY,
        mode=WebRtcMode.SENDRECV,
        video_frame_callback=on_frame,
        on_video_ended=controller.stop,
        rtc_configuration={
            "iceServers": [{"urls": ["stun:stun.l.google.com:19302"]}]
        },
        media_stream_constraints={
            "video": {
                "width": {"ideal": 1280},
                "height": {"ideal": 720},
                "frameRate": {"ideal": 20, "max": 30},
                "facingMode": "environment",
            },
            "audio": False,
        },
        media_toggle_controls=False,
        sendback_audio=False,
    )

    if ctx.state.playing:
        controller.start()
    else:
        controller.stop()
        st.info("Klik **START** pada kamera di atas untuk memulai Live Scan.")

    c1, c2 = st.columns(2)
    with c1:
        if st.button(
            "Pindai Sekarang", type="primary", width="stretch",
            disabled=not ctx.state.playing, key="live_scan_now",
        ):
            controller.request_scan()
            st.caption("Permintaan scan dicatat; berjalan setelah marker terlihat.")
    with c2:
        st.caption("Kamera: **aktif**" if ctx.state.playing else "Kamera: **belum aktif**")


@st.fragment(run_every="1s")
def _live_status_fragment():
    """Poll the background worker without re-rendering the whole result view."""
    controller = st.session_state.get("live_scan_controller")
    if controller is None:
        st.info("Live scan belum disiapkan.")
        return
    snap = controller.snapshot()
    label = LIVE_STATUS_LABELS.get(snap.status, snap.status)
    st.markdown(f'<div class="omr-file">Status: {label}</div>', unsafe_allow_html=True)
    st.caption(snap.message)
    if snap.result_id and snap.result_id != st.session_state.get("live_result_id", 0):
        st.session_state["live_result_id"] = snap.result_id
        st.rerun()


def _render_live_result(tmpl):
    _live_status_fragment()
    controller = st.session_state.get("live_scan_controller")
    if controller is None:
        st.info("Buka mode Live Scan untuk menyiapkan kamera.")
        return

    snap = controller.snapshot()
    if snap.result is None:
        st.info("Belum ada hasil. Arahkan lembar ke kamera atau klik **Pindai Sekarang**.")
        return

    out = snap.result
    s = out.get("summary", {}) or {}
    if not snap.saved:
        if s.get("processing_status") == "success":
            if st.button(
                "Simpan hasil", type="primary", width="stretch",
                key=f"live_save_{snap.result_id}",
            ):
                _commit_output(out, tmpl, out.get("source_bytes"))
                controller.mark_saved(snap.result_id)
                st.rerun()
        else:
            st.warning("Lembar ini tidak terbaca otomatis. Simpan hanya jika ingin ditinjau manual.")
            if st.button(
                "Simpan sebagai perlu tinjau", width="stretch",
                key=f"live_save_review_{snap.result_id}",
            ):
                _commit_output(out, tmpl, out.get("source_bytes"))
                controller.mark_saved(snap.result_id)
                st.rerun()
    else:
        st.success("Hasil sudah disimpan pada sesi ini.")

    _render_results([out], tmpl)


def _render_saved_results(tmpl):
    outputs = st.session_state.get("last_scan_outputs", [])
    if not outputs:
        st.info("Belum ada hasil. Unggah gambar atau ambil foto, lalu klik Proses Pindai.")
    else:
        _render_results(outputs, tmpl)


def _render_results(outputs, tmpl):
    names = [f"{i + 1}. {out['summary'].get('source_file', '—')}" for i, out in enumerate(outputs)]
    picked = st.selectbox("Lembar", names, index=len(names) - 1)
    out = outputs[int(picked.split(".")[0]) - 1]
    s = out.get("summary", {})

    status = s.get("processing_status")
    if status == "needs_review":
        st.warning(s.get("error_message", "Lembar ini perlu ditinjau manual."))
        st.caption("Jawaban tidak dapat dibaca otomatis. Isi atau koreksi manual di halaman Hasil & Laporan.")
        for w in s.get("warnings", []):
            st.caption(str(w))
        if st.button("Buka Hasil & Laporan", key="review_goto_results"):
            navigasi.go("hasil_laporan")
        return
    if status != "success":
        st.error(_friendly_error(s.get("error_message", "")))
        with st.expander("Detail teknis"):
            st.caption(f"Tahap: {STAGE_LABELS.get(s.get('stage_reached', ''), s.get('stage_reached', '—'))}")
            st.code(s.get("error_message", "—"))
        for w in s.get("warnings", []):
            st.warning(str(w))
        return

    tab_sum, tab_stage, tab_review = st.tabs(["Ringkasan", "Tahap PCD", "Tinjau jawaban"])

    with tab_sum:
        st.markdown(
            f'<div class="omr-file">Lembar: {str(s.get("source_file", "—"))}</div>',
            unsafe_allow_html=True,
        )
        c1, c2, c3 = st.columns(3)
        c1.metric("Benar", s.get("correct", 0))
        c2.metric("Salah", s.get("incorrect", 0))
        c3.metric("Kosong", s.get("blank", 0))
        c4, c5 = st.columns(2)
        c4.metric("Ganda/Ragu", int(s.get("multiple", 0)) + int(s.get("uncertain", 0)))
        c5.metric("Nilai", f"{float(s.get('percentage', 0)):.1f}%")
        for w in s.get("warnings", []):
            st.warning(str(w))
        ann = out.get("annotated_png") or s.get("annotated_image_bytes")
        if ann:
            st.image(ann, caption="Lembar teranotasi", width="stretch")
            st.markdown(
                '<div class="omr-legend">'
                '<span><i class="omr-dot omr-dot-green"></i>Terisi/benar</span>'
                '<span><i class="omr-dot omr-dot-red"></i>Ganda/salah</span>'
                '<span><i class="omr-dot omr-dot-yellow"></i>Kosong</span>'
                "</div>",
                unsafe_allow_html=True,
            )
            st.download_button(
                "Unduh anotasi", ann, file_name=f"annotated_{s.get('timestamp', '')[:19].replace(':', '-')}.png",
                mime="image/png", key=f"dl_{s.get('timestamp', '')}",
            )

    with tab_stage:
        viz = out.get("viz") or s.get("viz_stages") or {}
        if not viz:
            st.info("Live Scan memakai mode ringkas; tahap PCD tidak disimpan. Gunakan Unggah/Kamera untuk tahap lengkap.")
        for title, keys in STAGE_GROUPS:
            images = [(label, viz[k]) for label, k in keys if k in viz]
            if not images:
                continue
            with st.expander(title, expanded=False):
                cols = st.columns(2)
                for i, (name, blob) in enumerate(images):
                    cols[i % 2].image(blob, caption=name, width="stretch")

    with tab_review:
        qres = s.get("question_results", [])
        targets = [q for q in qres if q.get("status") in ("multiple", "uncertain", "blank")]
        if not targets:
            st.success("Semua jawaban terbaca tanpa perlu tinjauan.")
        else:
            st.write(f"{len(targets)} soal perlu perhatian.")
            labels = tmpl.option_labels if hasattr(tmpl, "option_labels") else ["A", "B", "C", "D", "E"]
            corr = st.session_state.setdefault(f"scan_corr_{s.get('timestamp', '')}", {})
            for q in targets:
                qn = q["question_num"]
                choices = ["(Kosong)"] + list(labels)
                cur = corr.get(str(qn), q.get("student_answer"))
                idx = choices.index(cur) if cur in choices else 0
                sel = st.selectbox(
                    f"Soal {qn} · kunci {q.get('correct_answer')} · status {q.get('status')}",
                    choices, index=idx, key=f"scan_cs_{s.get('timestamp', '')}_{qn}",
                )
                corr[str(qn)] = None if sel == "(Kosong)" else sel
            if st.button("Terapkan koreksi", type="primary", key=f"scan_apply_{s.get('timestamp', '')}"):
                try:
                    from pages.hasil_laporan import _apply
                    _apply(s, corr)
                    st.success("Koreksi diterapkan dan nilai dihitung ulang.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Gagal menerapkan koreksi: {exc}")
            if st.button("Buka Hasil & Laporan", key="scan_goto_results"):
                navigasi.go("hasil_laporan")


def show():
    st.header("Pindai & Nilai")
    tmpl_dict = st.session_state.get("current_template")
    if not tmpl_dict:
        with st.container(border=True):
            st.markdown('<div class="omr-panel-title">Belum ada template aktif</div>', unsafe_allow_html=True)
            st.write("Aktifkan template terlebih dahulu agar jawaban dapat dinilai.")
            if st.button("Buka Template", type="primary"):
                navigasi.go("template_ujian")
        return

    try:
        tmpl = TemplateBuilder().import_from_dict(tmpl_dict)
    except Exception as exc:
        st.error(f"Template tidak dapat dimuat: {exc}")
        return

    tampilan.render_grading_context(
        (
            tmpl_dict.get("title", "—"),
            tmpl_dict.get("num_questions", 0),
            tmpl_dict.get("num_options", 0),
        ),
        tmpl_dict.get("answer_key", {}),
        tmpl_dict.get("option_labels", ["A", "B", "C", "D", "E"]),
        switcher=lambda: _template_switcher(tmpl_dict),
    )

    mode = st.segmented_control(
        "Sumber gambar",
        SOURCE_MODES,
        default=st.session_state.get("scanner_source", SOURCE_MODES[0]),
        key="scanner_source",
    )
    if mode != "Live Scan":
        controller = st.session_state.get("live_scan_controller")
        if controller is not None:
            controller.stop()

    columns = st.columns([1.15, 1] if mode == "Live Scan" else [1, 1], gap="large")
    left, right = columns

    with left:
        st.subheader("Input lembar jawaban")
        if mode != "Live Scan":
            st.checkbox(
                "Simpan gambar tiap tahap ke folder data/scans",
                value=bool(st.session_state.get("simpan_tahap", False)),
                key="simpan_tahap",
                help="Menyimpan urutan gambar proses (gambar asli, grayscale, blur, ambang, tepi, dst.) dengan nama berurutan.",
            )
        if mode == "Unggah Gambar":
            st.caption("Gunakan lembar jawaban PDF dari aplikasi ini. Empat marker sudut harus terlihat.")
            _render_upload(tmpl)
        elif mode == "Kamera":
            _render_camera(tmpl)
        else:
            _render_live_input(tmpl, tmpl_dict)

    with right:
        st.subheader("Hasil pemrosesan")
        if mode == "Live Scan":
            _render_live_result(tmpl)
        else:
            _render_saved_results(tmpl)


if __name__ == "__main__":
    navigasi.run_page("pemindai", show, show_sidebar_status=False)
