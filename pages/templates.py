"""
Template Builder page — create, edit, import, and export exam templates.
"""
import json
import streamlit as st
from modules.config import MAX_QUESTIONS
from modules.template_builder import TemplateBuilder, ExamTemplate
from modules.storage import StorageManager
from modules import shell

builder = TemplateBuilder()
storage = StorageManager()


def _template_to_dict(t: ExamTemplate) -> dict:
    return {
        "id": t.id,
        "title": t.title,
        "num_questions": t.num_questions,
        "num_options": t.num_options,
        "option_labels": t.option_labels,
        "answer_key": t.answer_key,
        "instructions": t.instructions,
        "created_at": t.created_at,
        "schema_version": t.schema_version,
    }


def _norm_key(ak: dict, nq: int, labels: list) -> dict:
    out = {}
    for q in range(1, nq + 1):
        v = (ak or {}).get(str(q), labels[0])
        out[str(q)] = v if v in labels else labels[0]
    return out


def show():
    st.caption("Buat template ujian, atur jumlah soal & opsi, lalu tentukan kunci jawaban (1 jawaban benar per soal).")

    tab_new, tab_import, tab_saved = st.tabs(
        ["Buat Template", "Import JSON", "Template Tersimpan"]
    )

    # -------------------- Create --------------------
    with tab_new:
        c1, c2 = st.columns([2, 1])
        with c1:
            title = st.text_input(
                "Judul Ujian *",
                value=st.session_state.get("tmpl_title", ""),
                placeholder="Contoh: UAS Matematika Semester 1",
                key="tmpl_title_in",
            )
            instructions = st.text_area(
                "Instruksi (opsional)",
                value=st.session_state.get(
                    "tmpl_instr",
                    "Gunakan pensil 2B. Isi bulatan sepenuhnya. Hapus bersih jika ingin mengubah jawaban.",
                ),
                height=90,
                key="tmpl_instr_in",
            )
        with c2:
            num_questions = int(st.number_input(
                "Jumlah Soal *", min_value=1, max_value=MAX_QUESTIONS,
                value=int(st.session_state.get("tmpl_num_q", 20)), step=1, key="tmpl_nq_in",
            ))
            st.caption(f"Maksimal {MAX_QUESTIONS} soal per lembar (3 kolom × 20 baris).")
            num_options = int(st.number_input(
                "Jumlah Opsi *", min_value=2, max_value=5,
                value=int(st.session_state.get("tmpl_num_opt", 5)), step=1, key="tmpl_no_in",
            ))
            option_labels = list("ABCDE")[:num_options]
            st.caption(f"Opsi: **{', '.join(option_labels)}**")

        # sync config
        cfg = f"{num_questions}|{num_options}"
        if st.session_state.get("tmpl_cfg") != cfg:
            st.session_state["tmpl_answer_key"] = _norm_key(
                st.session_state.get("tmpl_answer_key", {}), num_questions, option_labels
            )
            st.session_state["tmpl_cfg"] = cfg
        st.session_state.update({
            "tmpl_title": title, "tmpl_instr": instructions,
            "tmpl_num_q": num_questions, "tmpl_num_opt": num_options,
        })

        ak = _norm_key(st.session_state.get("tmpl_answer_key", {}), num_questions, option_labels)

        st.divider()
        st.subheader("Kunci Jawaban")
        b1, b2, b3 = st.columns([1, 1, 2])
        with b1:
            fill_v = st.selectbox("Isi semua", option_labels, key="fill_all_v")
        with b2:
            if st.button("Terapkan ke semua", width="stretch"):
                ak = {str(q): fill_v for q in range(1, num_questions + 1)}
                st.session_state["tmpl_answer_key"] = ak
                st.rerun()
        with b3:
            st.caption("Tip: ubah pilihan per soal di bawah, lalu klik **Simpan & Aktifkan**.")

        # Editable grid via data_editor for reliability
        import pandas as pd
        df = pd.DataFrame({
            "No": list(range(1, num_questions + 1)),
            "Jawaban Benar": [ak[str(q)] for q in range(1, num_questions + 1)],
        })
        edited = st.data_editor(
            df,
            width="stretch",
            hide_index=True,
            height=min(420, 48 + 35 * min(num_questions, 12)),
            column_config={
                "No": st.column_config.NumberColumn("No", disabled=True, width="small"),
                "Jawaban Benar": st.column_config.SelectboxColumn(
                    "Jawaban Benar", options=option_labels, required=True, width="medium"
                ),
            },
            key="ak_editor",
        )
        for _, row in edited.iterrows():
            ak[str(int(row["No"]))] = row["Jawaban Benar"]
        st.session_state["tmpl_answer_key"] = ak

        st.divider()
        err = []
        if not title.strip():
            err.append("Judul ujian wajib diisi.")
        missing = [q for q in range(1, num_questions + 1) if ak.get(str(q)) not in option_labels]
        if missing:
            err.append(f"Kunci jawaban belum lengkap: {len(missing)} soal.")
        for e in err:
            st.warning(e)

        a1, a2, a3 = st.columns(3)
        with a1:
            if st.button("Simpan & Aktifkan", type="primary", width="stretch", disabled=bool(err)):
                _save(title, num_questions, num_options, instructions, ak)
        with a2:
            if st.button("Muat Template Default", width="stretch"):
                _load_default()
        with a3:
            export_obj = {
                "schema_version": "1.0",
                "title": title.strip() or "Template",
                "num_questions": num_questions,
                "num_options": num_options,
                "option_labels": option_labels,
                "answer_key": ak,
                "instructions": instructions,
            }
            st.download_button(
                "Download JSON", data=json.dumps(export_obj, indent=2, ensure_ascii=False).encode("utf-8"),
                file_name=f"template_{(title.strip() or 'preview').replace(' ','_')[:30]}.json",
                mime="application/json", width="stretch",
            )

        curr = st.session_state.get("current_template")
        if curr:
            st.success(f"Template aktif: **{curr.get('title')}** ({curr.get('num_questions')} soal, {curr.get('num_options')} opsi)")

    # -------------------- Import --------------------
    with tab_import:
        st.subheader("Import Template dari JSON")
        up = st.file_uploader("Pilih file .json", type=["json"], key="tmpl_up")
        if up:
            try:
                raw = json.loads(up.read().decode("utf-8"))
                obj = builder.import_from_dict(raw)
                valid, errors = builder.validate_template(obj)
                if not valid:
                    st.error("Template tidak valid:")
                    for e in errors:
                        st.write(f"- {e}")
                else:
                    st.success(f"Valid: **{obj.title}** — {obj.num_questions} soal, {obj.num_options} opsi")
                    with st.expander("Preview kunci jawaban"):
                        cols = st.columns(5)
                        for i, (q, a) in enumerate(sorted(obj.answer_key.items(), key=lambda x: int(x[0]))):
                            cols[i % 5].write(f"**{q}.** {a}")
                    if st.button("Aktifkan & Simpan", type="primary"):
                        st.session_state["current_template"] = _template_to_dict(obj)
                        builder.export_to_json(obj)
                        st.rerun()
            except Exception as e:
                st.error(f"Gagal import: {e}")

    # -------------------- Saved --------------------
    with tab_saved:
        st.subheader("Template Tersimpan (Lokal)")
        items = builder.list_templates()
        if not items:
            st.info("Belum ada template tersimpan.")
            if st.button("Muat Template Default", key="def_saved"):
                _load_default()
            return
        for it in items:
            with st.expander(f"{it['title']}  ·  {it['num_questions']} soal  ·  {it['num_options']} opsi"):
                st.caption(f"ID: {it['id']}  ·  {str(it.get('created_at',''))[:10]}")
                c1, c2, c3 = st.columns(3)
                with c1:
                    if st.button("Aktifkan", key=f"act_{it['id']}", width="stretch"):
                        try:
                            obj = builder.import_from_json(it["filepath"])
                            st.session_state["current_template"] = _template_to_dict(obj)
                            st.rerun()
                        except Exception as e:
                            st.error(f"Gagal: {e}")
                with c2:
                    try:
                        raw = open(it["filepath"], encoding="utf-8").read()
                        st.download_button("Download", data=raw.encode("utf-8"),
                            file_name=f"{it['id']}.json", mime="application/json",
                            key=f"dl_{it['id']}", width="stretch")
                    except Exception:
                        st.caption("Tidak dapat membaca file.")
                with c3:
                    if st.button("Hapus", key=f"del_{it['id']}", width="stretch"):
                        storage.delete_template(it["filepath"])
                        curr = st.session_state.get("current_template") or {}
                        if curr.get("id") == it["id"]:
                            st.session_state["current_template"] = None
                        st.rerun()


def _save(title, nq, no, instr, ak):
    try:
        obj = builder.create_template(title.strip(), nq, no, instr)
        obj = builder.set_answer_key(obj, ak)
        ok, errs = builder.validate_template(obj)
        if not ok:
            st.error("Template tidak valid:")
            for e in errs:
                st.write(f"- {e}")
            return
        builder.export_to_json(obj)
        st.session_state["current_template"] = _template_to_dict(obj)
        st.success(f"Template **{obj.title}** disimpan dan diaktifkan.")
        st.rerun()
    except Exception as e:
        st.error(f"Gagal menyimpan: {e}")


def _load_default():
    try:
        obj = builder.get_default_template()
        builder.export_to_json(obj)
        st.session_state["current_template"] = _template_to_dict(obj)
        st.session_state["tmpl_title"] = obj.title
        st.session_state["tmpl_num_q"] = obj.num_questions
        st.session_state["tmpl_num_opt"] = obj.num_options
        st.session_state["tmpl_instr"] = obj.instructions
        st.session_state["tmpl_answer_key"] = obj.answer_key
        st.session_state["tmpl_cfg"] = f"{obj.num_questions}|{obj.num_options}"
        st.rerun()
    except Exception as e:
        st.error(f"Gagal memuat default: {e}")

if __name__ == "__main__":
    shell.run_page("templates", show)
