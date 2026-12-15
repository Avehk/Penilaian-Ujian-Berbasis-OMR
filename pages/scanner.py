"""
Auto Grading / Scanner page — upload or capture answer sheets and run OMR processing.
"""
import io
from datetime import datetime

import streamlit as st
from PIL import Image

from modules.template_builder import TemplateBuilder
from modules.pipeline import OMRPipeline
from modules.image_preprocessing import ImagePreprocessor
from modules.visualization import Visualizer
from modules.storage import StorageManager
from modules import shell

storage = StorageManager()
visualizer = Visualizer()


def show():
    st.caption("Upload foto/scan lembar jawaban. Deteksi marker, NIM, dan jawaban berjalan otomatis (tanpa threshold manual).")

    tmpl_dict = st.session_state.get("current_template")
    if not tmpl_dict:
        st.error("Belum ada template aktif.")
        if st.button("Ke Template Builder", type="primary"):
            shell.go("templates")
        return

    try:
        tmpl = TemplateBuilder().import_from_dict(tmpl_dict)
    except Exception as e:
        st.error(f"Template tidak dapat dimuat: {e}"); return

    st.success(f"Template aktif: **{tmpl.title}** — {tmpl.num_questions} soal, opsi {', '.join(tmpl.option_labels)}")
    st.warning("Untuk akurasi terbaik, gunakan lembar jawaban yang di-**generate dari aplikasi ini** (PDF). Foto/scan: 4 marker sudut terlihat, terang, tajam, tegak lurus.")

    mode_label = st.radio(
        "Mode pemrosesan", ["Sederhana", "Visualisasi Lengkap"],
        index=0 if st.session_state.get("processing_mode", "simple") == "simple" else 1,
        horizontal=True,
    )
    full_viz = mode_label == "Visualisasi Lengkap"
    st.session_state["processing_mode"] = "full_visualization" if full_viz else "simple"

    tab_up, tab_cam = st.tabs(["Upload Gambar", "Kamera"])
    with tab_up:
        files = st.file_uploader("Pilih gambar lembar jawaban", type=["jpg","jpeg","png"], accept_multiple_files=True, key="scanner_upload")
        file_items = []
        if files:
            for f in files:
                try: b = f.getvalue()
                except Exception:
                    try: b = f.read()
                    except Exception: b = b""
                if b: file_items.append((getattr(f, "name", "upload"), b))

        if not file_items:
            st.info("Belum ada file dipilih.")
        else:
            st.write(f"{len(file_items)} file siap diproses.")
            with st.expander("Preview", expanded=len(file_items)<=4):
                cols = st.columns(min(len(file_items),3))
                for i,(name,b) in enumerate(file_items):
                    try: cols[i%3].image(Image.open(io.BytesIO(b)), caption=name, width="stretch")
                    except Exception: cols[i%3].warning(f"Preview gagal: {name}")
            c1,c2 = st.columns(2)
            if c1.button(f"Proses & Nilai ({len(file_items)} file)", type="primary", width="stretch", key="btn_proc"):
                _process_batch(file_items, tmpl, full_viz)
            if c2.button("Hapus Hasil Sesi", width="stretch", key="btn_clr"):
                st.session_state["grading_results"]=[]; st.session_state["last_scan_outputs"]=[]; st.rerun()

    with tab_cam:
        st.markdown(
            """
            <div class="omr-card">
              <b>Tips foto webcam</b>
              <ul class="omr-muted" style="margin:6px 0 0 18px; padding:0;">
                <li>Kertas mengisi frame; ke-4 marker sudut terlihat jelas.</li>
                <li>Cahaya terang tanpa silau/bayangan, fokus, dan tahan HP tetap.</li>
                <li>Isi bulatan gelap &amp; penuh. Foto HD dari galeri lebih akurat daripada webcam.</li>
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
            if st.button("Proses Foto Ini", type="primary", key="btn_cam"):
                if data:
                    res = _run_one(data, "camera.jpg", tmpl, full_viz)
                    st.session_state.setdefault("grading_results", []).append(res["summary"])
                    st.session_state.setdefault("last_scan_outputs", []).append(res)
                    _render_one(res)

    outputs = st.session_state.get("last_scan_outputs", [])
    if outputs:
        st.divider(); st.subheader("Hasil Terakhir")
        okn = sum(1 for o in outputs if o["summary"].get("processing_status")=="success")
        st.write(f"Berhasil: {okn}/{len(outputs)}")
        for out in outputs[-8:]: _render_one(out, compact=True)
        if st.button("Ke Hasil & Laporan", type="primary", key="goto_res"):
            shell.go("results")


def _show_quality(data: bytes, cam_key: int):
    """Quick pre-flight quality check on the captured frame (no OMR run)."""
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
        st.warning(
            "Kualitas foto perlu diperbaiki: " + detail
            + ". Anda tetap bisa memproses, tapi hasil mungkin kurang akurat."
        )
    else:
        st.success(
            f"Kualitas foto baik ({w}×{h}, ketajaman {quality.get('blur_score', 0):.0f})."
        )

    if st.button("🔄 Ambil Ulang", key=f"retake_{cam_key}"):
        st.session_state["cam_key"] = cam_key + 1
        st.rerun()


def _process_batch(file_items, tmpl, full_viz: bool):
    if not file_items:
        st.warning("Harap pilih gambar terlebih dahulu."); return
    results = st.session_state.get("grading_results", [])
    outputs=[]; prog=st.progress(0); status=st.empty(); ok=fail=review=0
    for i,(name,data) in enumerate(file_items):
        status.write(f"Memproses {i+1}/{len(file_items)}: **{name}**")
        try:
            out=_run_one(data,name,tmpl,full_viz)
            s=out["summary"]; outputs.append(out); results.append(s)
            try: storage.save_scan_image(data,name)
            except Exception: pass
            if s.get("processing_status")=="success":
                ok+=1
                if s.get("uncertain",0)>0 or s.get("multiple",0)>0: review+=1
            else: fail+=1
        except Exception as e:
            fail+=1; s=_fail_summary(tmpl.title,name,str(e)); results.append(s)
            outputs.append({"summary":s,"annotated_png":None,"viz":{}})
        prog.progress((i+1)/len(file_items))
    status.empty()
    st.session_state["grading_results"]=results; st.session_state["last_scan_outputs"]=outputs
    st.info(f"Selesai. Berhasil: {ok} · Gagal: {fail} · Perlu tinjau: {review}")
    if ok and st.button("Lihat Hasil Lengkap", type="primary", key="goto_batch"):
        shell.go("results")


def _run_one(img_bytes: bytes, filename: str, tmpl, full_viz: bool) -> dict:
    pipeline = OMRPipeline(tmpl, fill_threshold=None)
    result = pipeline.process(img_bytes, full_visualization=full_viz)
    if not (result.success and result.grading_result):
        s=_fail_summary(tmpl.title, filename, result.error_message or "Pemrosesan gagal.")
        s["warnings"]=result.warnings; s["stage_reached"]=result.stage_reached
        return {"summary":s,"annotated_png":None,"viz":{}}
    gr=result.grading_result
    ann_png = visualizer.image_to_bytes(result.annotated,"PNG") if result.annotated is not None else None
    s={
        "nim":gr.nim,"exam_title":gr.exam_title,"total_questions":gr.total_questions,
        "correct":gr.correct,"incorrect":gr.incorrect,"blank":gr.blank,"multiple":gr.multiple,"uncertain":gr.uncertain,
        "score":gr.score,"percentage":gr.percentage,"processing_status":"success",
        "source_file":filename,"timestamp":datetime.now().isoformat(),"warnings":result.warnings,
        "question_results":[{"question_num":qr.question_num,"correct_answer":qr.correct_answer,"student_answer":qr.student_answer,
            "is_correct":qr.is_correct,"status":qr.status,"confidence":qr.confidence,
            "manually_corrected":qr.manually_corrected,"original_answer":qr.original_answer} for qr in gr.question_results],
    }
    if ann_png: s["annotated_image_bytes"]=ann_png
    viz={}
    if full_viz:
        warped_show = result.warped_color if result.warped_color is not None else result.warped
        for name,im in [("Original",result.original),("Grayscale",result.gray),("Blur",result.blurred),("Edges",result.edges),
                        ("Contours",result.contours_img),("Paper Detected",result.paper_detected_img),("Warped",warped_show),
                        ("Threshold",result.threshold_img),("Bubble Grid",result.bubble_grid_img),("Annotated",result.annotated)]:
            if im is not None:
                try: viz[name]=visualizer.image_to_bytes(im,"PNG")
                except Exception: pass
        s["viz_stages"]=viz
    return {"summary":s,"annotated_png":ann_png,"viz":viz}


def _fail_summary(title, filename, msg):
    return {"nim":"—","exam_title":title,"source_file":filename,"processing_status":"failed","error_message":msg,
            "timestamp":datetime.now().isoformat(),"correct":0,"incorrect":0,"blank":0,"multiple":0,"uncertain":0,
            "score":0,"percentage":0,"total_questions":0,"question_results":[],"warnings":[]}


def _render_one(out, compact=False):
    s=out.get("summary",{}); fn=s.get("source_file","—"); ok=s.get("processing_status")=="success"
    with st.expander(f"{'OK' if ok else 'GAGAL'} — {fn} — NIM {s.get('nim','—')}", expanded=not compact and ok):
        if not ok:
            st.error(s.get("error_message","Gagal.")); 
            if s.get("stage_reached"): st.caption(f"Tahap: {s['stage_reached']}")
            for w in s.get("warnings",[]): st.warning(str(w))
            return
        c1,c2,c3,c4,c5=st.columns(5)
        c1.metric("Benar",s.get("correct",0)); c2.metric("Salah",s.get("incorrect",0)); c3.metric("Kosong",s.get("blank",0))
        c4.metric("Ganda/Ragu",s.get("multiple",0)+s.get("uncertain",0)); c5.metric("Nilai",f"{s.get('percentage',0):.1f}%")
        for w in s.get("warnings",[]): st.warning(str(w))
        if s.get("uncertain",0)>0 or s.get("multiple",0)>0:
            st.info("Jawaban ganda/ragu tidak ditebak — koreksi manual di Hasil & Laporan.")
        ann=out.get("annotated_png") or s.get("annotated_image_bytes")
        if ann:
            st.image(ann, caption="Teranotasi", width="stretch")
            st.download_button("Download anotasi", ann, file_name=f"annotated_{s.get('nim','x')}.png", mime="image/png", key=f"dl_{fn}_{s.get('timestamp','')}_{compact}")
        viz=out.get("viz") or s.get("viz_stages") or {}
        if viz:
            with st.expander("Visualisasi tahap pemrosesan"):
                cols=st.columns(2)
                for i,(name,b) in enumerate(viz.items()): cols[i%2].image(b, caption=name, width="stretch")

if __name__ == "__main__":
    shell.run_page("scanner", show)
