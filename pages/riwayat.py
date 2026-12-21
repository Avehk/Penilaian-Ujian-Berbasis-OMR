"""
Processing History page — view and manage persisted grading results.
"""
from datetime import datetime

import pandas as pd
import streamlit as st

from modules.tahap_08_simpan_data import StorageManager
from modules import navigasi

storage = StorageManager()


def show():
    st.header("Riwayat")
    st.caption("Daftar hasil penilaian yang tersimpan secara lokal.")

    results = storage.load_all_results()

    if not results:
        st.info(
            "Belum ada riwayat pemrosesan tersimpan.\n\n"
            "Hasil akan muncul di sini setelah lembar jawaban berhasil diproses."
        )
        if st.button("Ke Scanner", type="primary"):
            navigasi.go("pemindai")
        return

    # --- Summary ---
    st.metric("Total Tersimpan", len(results))

    # --- Export all ---
    col_csv, col_json = st.columns(2)
    with col_csv:
        csv_bytes = storage.export_csv(results)
        st.download_button(
            "⬇️ Export Semua ke CSV",
            data=csv_bytes,
            file_name=f"riwayat_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            mime="text/csv",
            width="stretch",
        )
    with col_json:
        import json
        json_bytes = json.dumps(results, indent=2, default=str).encode()
        st.download_button(
            "⬇️ Export Semua ke JSON",
            data=json_bytes,
            file_name=f"riwayat_{datetime.now().strftime('%Y%m%d_%H%M')}.json",
            mime="application/json",
            width="stretch",
        )

    st.divider()

    # --- Clear all ---
    if st.button("🗑️ Hapus Semua Riwayat", type="secondary"):
        st.session_state["confirm_clear_hist"] = True

    if st.session_state.get("confirm_clear_hist"):
        st.warning("Anda yakin ingin menghapus semua riwayat? Tindakan ini tidak dapat dibatalkan.")
        col_yes, col_no = st.columns(2)
        with col_yes:
            if st.button("Ya, Hapus Semua", type="primary"):
                for r in results:
                    fp = r.get("_filepath")
                    if fp:
                        try:
                            import pathlib
                            pathlib.Path(fp).unlink(missing_ok=True)
                        except Exception:
                            pass
                st.session_state["confirm_clear_hist"] = False
                st.session_state["grading_results"] = []
                st.success("Semua riwayat dihapus.")
                st.rerun()
        with col_no:
            if st.button("Batal"):
                st.session_state["confirm_clear_hist"] = False
                st.rerun()

    st.divider()

    # --- Table ---
    st.subheader("Daftar Riwayat")
    df_rows = []
    for r in results:
        ts = r.get("timestamp") or r.get("created_at", "—")
        if ts and ts != "—":
            try:
                ts = ts[:19].replace("T", " ")
            except Exception:
                pass
        df_rows.append({
            "File": r.get("source_file", "—"),
            "Ujian": r.get("exam_title", "—"),
            "Benar": r.get("correct", 0),
            "Salah": r.get("incorrect", 0),
            "Skor": f"{r.get('score', 0):.1f}",
            "Persentase": f"{r.get('percentage', 0):.1f}%",
            "Status": {
                "success": "Berhasil",
                "needs_review": "Perlu tinjau",
                "failed": "Gagal",
            }.get(r.get("processing_status"), r.get("processing_status", "—")),
            "Waktu": ts,
        })

    df = pd.DataFrame(df_rows)
    st.dataframe(df, width="stretch", hide_index=True)

    st.divider()

    # --- Individual entries ---
    st.subheader("Detail Per Entri")
    for i, r in enumerate(results):
        pct = r.get("percentage", 0)
        status = r.get("processing_status", "—")
        label_status = {
            "success": "Berhasil",
            "needs_review": "Perlu tinjau",
            "failed": "Gagal",
        }.get(status, status)

        with st.expander(
            f"{label_status} · {r.get('source_file', '—')}  |  {pct:.1f}%  |  {r.get('exam_title', '—')}"
        ):
            if status == "needs_review":
                st.warning(r.get("error_message", "Lembar perlu ditinjau manual."))
            elif status != "success":
                st.error(r.get("error_message", "Gagal diproses."))
            else:
                cols = st.columns(5)
                cols[0].metric("Benar", r.get("correct", 0))
                cols[1].metric("Salah", r.get("incorrect", 0))
                cols[2].metric("Kosong", r.get("blank", 0))
                cols[3].metric("Skor", f"{r.get('score', 0):.1f}")
                cols[4].metric("Persentase", f"{pct:.1f}%")

            fp = r.get("_filepath", "")
            st.caption(f"File: {fp}")
            if fp:
                if st.button("🗑️ Hapus Entri Ini", key=f"del_hist_{i}"):
                    try:
                        import pathlib
                        pathlib.Path(fp).unlink(missing_ok=True)
                        st.success("Entri dihapus.")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Gagal menghapus: {e}")

if __name__ == "__main__":
    navigasi.run_page("riwayat", show)
