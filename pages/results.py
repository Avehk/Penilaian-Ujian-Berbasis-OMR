"""
Results & Report page — view grading results, apply manual corrections, and export.
"""
from datetime import datetime
import pandas as pd
import streamlit as st

from modules.report_generator import ReportGenerator
from modules.storage import StorageManager
from modules.grading import GradingResult, QuestionResult
from modules import shell, ui

storage = StorageManager()
report_gen = ReportGenerator()


def show():
    st.header("Hasil & Laporan")
    tmpl_dict = st.session_state.get("current_template") or {}
    ui.render_grading_context(
        None if not tmpl_dict else (
            tmpl_dict.get("title", "—"),
            tmpl_dict.get("num_questions", 0),
            tmpl_dict.get("num_options", 0),
        ),
        tmpl_dict.get("answer_key", {}),
        tmpl_dict.get("option_labels", ["A", "B", "C", "D", "E"]),
    )
    results = st.session_state.get("grading_results", [])
    if not results:
        st.info("Belum ada hasil pada sesi ini. Proses lembar jawaban di halaman Scanner.")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("Ke Scanner", type="primary", width="stretch"):
                shell.go("scanner")
        with c2:
            if st.button("Ke Template Builder", width="stretch"):
                shell.go("templates")
        return

    successful = [r for r in results if r.get("processing_status") == "success"]
    failed = [r for r in results if r.get("processing_status") == "failed"]
    needs_review = [
        r for r in results
        if r.get("processing_status") == "needs_review"
        or (r.get("processing_status") == "success"
            and (r.get("uncertain", 0) > 0 or r.get("multiple", 0) > 0))
    ]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total", len(results))
    c2.metric("Berhasil", len(successful))
    c3.metric("Gagal", len(failed))
    c4.metric("Perlu ditinjau", len(needs_review))
    if successful:
        avg = sum(r.get("percentage", 0) for r in successful) / len(successful)
        st.caption(f"Rata-rata persentase (berhasil): **{avg:.1f}%**")

    st.divider()
    st.subheader("Ekspor")
    st.warning("Penyimpanan di Streamlit Cloud bersifat sementara. Unduh hasil sebelum keluar.")
    e1, e2, e3 = st.columns(3)
    with e1:
        st.download_button(
            "Ekspor CSV",
            data=storage.export_csv(results),
            file_name=f"hasil_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            mime="text/csv",
            width="stretch",
        )
    with e2:
        # strip large binary fields from JSON export
        slim = []
        for r in results:
            x = {k: v for k, v in r.items() if k not in ("annotated_image_bytes", "viz_stages")}
            slim.append(x)
        st.download_button(
            "Ekspor JSON",
            data=storage.export_json(slim),
            file_name=f"hasil_{datetime.now().strftime('%Y%m%d_%H%M')}.json",
            mime="application/json",
            width="stretch",
        )
    with e3:
        if st.button("Buat PDF Laporan Kelas", width="stretch", type="primary"):
            try:
                st.session_state["batch_pdf"] = report_gen.generate_batch_report(successful)
                st.success("Laporan kelas siap diunduh.")
            except Exception as e:
                st.error(f"Gagal: {e}")
    if st.session_state.get("batch_pdf"):
        st.download_button(
            "Ekspor PDF Laporan Kelas",
            data=st.session_state["batch_pdf"],
            file_name=f"laporan_kelas_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf",
            mime="application/pdf",
            type="primary",
        )

    st.divider()
    st.subheader("Tabel Hasil")
    filter_label = st.radio(
        "Filter status",
        ["Semua", "Berhasil", "Gagal", "Perlu ditinjau"],
        horizontal=True,
    )
    if filter_label == "Berhasil":
        shown = successful
    elif filter_label == "Gagal":
        shown = failed
    elif filter_label == "Perlu ditinjau":
        shown = needs_review
    else:
        shown = results

    if not shown:
        st.info(f"Tidak ada lembar dengan status **{filter_label}**.")
    else:
        rows = []
        for r in shown:
            rows.append({
                "File": r.get("source_file", "—"),
                "NIM": r.get("nim", "—"),
                "Ujian": r.get("exam_title", "—"),
                "Benar": r.get("correct", 0),
                "Salah": r.get("incorrect", 0),
                "Kosong": r.get("blank", 0),
                "Ganda": r.get("multiple", 0),
                "Ragu": r.get("uncertain", 0),
                "Skor": r.get("score", 0),
                "%": round(r.get("percentage", 0), 1),
                "Status": {
                    "success": "Berhasil",
                    "needs_review": "Perlu tinjau",
                    "failed": "Gagal",
                }.get(r.get("processing_status"), r.get("processing_status", "—")),
            })
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    st.divider()
    st.subheader("Detail & Koreksi Manual")
    for idx, r in enumerate(results):
        nim = r.get("nim", "—")
        status = r.get("processing_status")
        ok = status == "success"
        needs = status == "needs_review"
        tag = (
            " [perlu tinjau]"
            if needs or (ok and (r.get("uncertain", 0) > 0 or r.get("multiple", 0) > 0))
            else ""
        )
        bad = "TINJAU" if needs else ("OK" if ok else "GAGAL")
        with st.expander(f"{bad} | {r.get('source_file','—')} | NIM {nim} | {r.get('percentage',0):.1f}%{tag}"):
            if needs:
                st.warning(r.get("error_message", "Lembar perlu ditinjau manual."))
                for w in r.get("warnings", []):
                    st.caption(str(w))
            elif not ok:
                st.error(r.get("error_message", "Gagal diproses."))
                continue
            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("Benar", r.get("correct", 0))
            m2.metric("Salah", r.get("incorrect", 0))
            m3.metric("Kosong", r.get("blank", 0))
            m4.metric("Ganda/Ragu", r.get("multiple", 0) + r.get("uncertain", 0))
            m5.metric("%", f"{r.get('percentage', 0):.1f}")
            ann = r.get("annotated_image_bytes")
            if ann:
                st.image(ann, caption="Teranotasi", width="stretch")
                st.download_button(
                    "Download anotasi",
                    ann,
                    file_name=f"annotated_{nim}.png",
                    mime="image/png",
                    key=f"ann_{idx}",
                )
            qres = r.get("question_results", [])
            if qres:
                _table(qres)
                _corrections(r, qres, idx)
            if st.button("Simpan hasil ini (JSON lokal)", key=f"save_{idx}"):
                try:
                    slim = {k: v for k, v in r.items() if k not in ("annotated_image_bytes", "viz_stages")}
                    path = storage.save_result(slim)
                    st.success(f"Tersimpan: {path}")
                except Exception as e:
                    st.error(f"Gagal simpan: {e}")
            pdf_key = f"pdfi_bytes_{idx}"
            if st.button("Generate PDF laporan individu", key=f"pdfi_{idx}"):
                try:
                    st.session_state[pdf_key] = report_gen.generate_pdf_report(_to_gr(r))
                except Exception as e:
                    st.error(f"Gagal: {e}")
            if st.session_state.get(pdf_key):
                st.download_button(
                    "Download PDF individu",
                    st.session_state[pdf_key],
                    file_name=f"laporan_{nim}.pdf",
                    mime="application/pdf",
                    key=f"dlpdfi_{idx}",
                )


def _table(qres):
    map_s = {"correct": "Benar", "incorrect": "Salah", "blank": "Kosong", "multiple": "Ganda", "uncertain": "Ragu"}
    df = pd.DataFrame([{
        "No": q["question_num"],
        "Kunci": q["correct_answer"],
        "Jawaban": q.get("student_answer") or "—",
        "Status": map_s.get(q.get("status"), q.get("status")),
        "Koreksi": "Ya" if q.get("manually_corrected") else "",
        "Conf.": round(float(q.get("confidence", 0)), 2),
    } for q in qres])
    st.dataframe(df, width="stretch", hide_index=True, height=min(360, 40 + 35 * len(qres)))


def _corrections(r, qres, idx):
    targets = [q for q in qres if q.get("status") in ("multiple", "uncertain", "blank")]
    if not targets:
        return
    tmpl = st.session_state.get("current_template") or {}
    labels = tmpl.get("option_labels", ["A", "B", "C", "D", "E"])
    with st.container(border=True):
        st.markdown(f"**Koreksi manual** ({len(targets)} soal perlu perhatian)")
        corr = st.session_state.setdefault(f"corr_{idx}", {})
        for q in targets:
            qn = q["question_num"]
            choices = ["(Kosong)"] + labels
            cur = corr.get(str(qn), q.get("student_answer"))
            di = choices.index(cur) if cur in choices else 0
            sel = st.selectbox(
                f"Soal {qn} | status {q.get('status')} | kunci {q.get('correct_answer')}",
                choices,
                index=di,
                key=f"cs_{idx}_{qn}",
            )
            corr[str(qn)] = None if sel == "(Kosong)" else sel
        if st.button("Terapkan koreksi & hitung ulang", key=f"apply_{idx}", type="primary"):
            _apply(r, corr)
            st.session_state[f"corr_{idx}"] = corr
            st.rerun()


def _apply(r, corr):
    tmpl = st.session_state.get("current_template") or {}
    answer_key = tmpl.get("answer_key", {})
    qres = r.get("question_results", [])
    correct = incorrect = blank = multiple = uncertain = 0
    for q in qres:
        k = str(q["question_num"])
        if k in corr:
            if not q.get("manually_corrected"):
                q["original_answer"] = q.get("student_answer")
            q["student_answer"] = corr[k]
            q["manually_corrected"] = True
            ca = answer_key.get(k) or q.get("correct_answer", "")
            if corr[k] is None:
                q["status"], q["is_correct"] = "blank", False
            elif corr[k] == ca:
                q["status"], q["is_correct"] = "correct", True
            else:
                q["status"], q["is_correct"] = "incorrect", False
        s = q.get("status")
        if s == "correct":
            correct += 1
        elif s == "incorrect":
            incorrect += 1
        elif s == "blank":
            blank += 1
        elif s == "multiple":
            multiple += 1
        else:
            uncertain += 1
    total = r.get("total_questions") or len(qres) or 1
    r.update({
        "correct": correct,
        "incorrect": incorrect,
        "blank": blank,
        "multiple": multiple,
        "uncertain": uncertain,
        "score": float(correct),
        "percentage": round(correct / total * 100, 2),
        "question_results": qres,
    })


def _to_gr(r):
    qrs = [QuestionResult(
        question_num=q["question_num"],
        correct_answer=q["correct_answer"],
        student_answer=q.get("student_answer"),
        is_correct=q.get("is_correct", False),
        status=q.get("status", "blank"),
        confidence=q.get("confidence", 0.0),
        fill_densities=[],
        manually_corrected=q.get("manually_corrected", False),
        original_answer=q.get("original_answer"),
    ) for q in r.get("question_results", [])]
    return GradingResult(
        nim=r.get("nim", "—"),
        exam_title=r.get("exam_title", "—"),
        total_questions=r.get("total_questions", 0),
        correct=r.get("correct", 0),
        incorrect=r.get("incorrect", 0),
        blank=r.get("blank", 0),
        multiple=r.get("multiple", 0),
        uncertain=r.get("uncertain", 0),
        score=r.get("score", 0.0),
        percentage=r.get("percentage", 0.0),
        question_results=qrs,
        processing_status=r.get("processing_status", "success"),
    )


if __name__ == "__main__":
    shell.run_page("results", show, show_sidebar_status=False)