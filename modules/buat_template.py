"""
buat_template.py - Exam template creation, validation, persistence, and
retrieval for the OMR Exam Generator & Auto Grading System.

An ExamTemplate captures everything about a particular exam: its metadata,
the number of questions and answer options, and the authoritative answer key.
Templates are serialised to / deserialised from JSON files so they can be
stored alongside scanned answer sheets and results.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from modules.pengaturan import (
    MAX_QUESTIONS,
    SCHEMA_VERSION,
    SUPPORTED_OPTIONS,
    TEMPLATES_DIR,
)


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class ExamTemplate:
    """
    Represents a complete exam template.

    Attributes
    ----------
    id : str
        Unique identifier (UUID4) generated at creation time.
    title : str
        Human-readable exam title.
    num_questions : int
        Total number of questions on the answer sheet (1-100).
    num_options : int
        Number of answer choices per question (2-5).
    option_labels : list[str]
        Labels for each answer choice, e.g. ["A", "B", "C", "D", "E"].
    answer_key : dict[str, str]
        Mapping of question number string → correct option label,
        e.g. {"1": "A", "2": "C", ...}.
    instructions : str
        Instructions printed at the top of the answer sheet.
    created_at : str
        ISO-8601 timestamp (UTC) when the template was created.
    schema_version : str
        Version of the JSON schema used to serialise this template.
    """

    id: str
    title: str
    num_questions: int
    num_options: int
    option_labels: List[str]
    answer_key: Dict[str, str]
    instructions: str
    created_at: str
    schema_version: str


# ---------------------------------------------------------------------------
# Builder
# ---------------------------------------------------------------------------

class TemplateBuilder:
    """
    Factory and utility class for creating, validating, and persisting
    ExamTemplate objects.

    Typical usage
    -------------
    >>> builder = TemplateBuilder()
    >>> tmpl = builder.create_template("Mid-Term Exam", num_questions=40, num_options=5)
    >>> tmpl = builder.set_answer_key(tmpl, {"1": "A", "2": "B", ...})
    >>> ok, errors = builder.validate_template(tmpl)
    >>> path = builder.export_to_json(tmpl)
    """

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def create_template(
        self,
        title: str,
        num_questions: int = 20,
        num_options: int = 5,
        instructions: str = "",
    ) -> ExamTemplate:
        """
        Create a new ExamTemplate with an empty answer key.

        Parameters
        ----------
        title : str
            Exam title shown on the answer sheet header.
        num_questions : int
            Number of questions, must be between 1 and 60.
        num_options : int
            Number of answer choices per question, must be between 2 and 5.
        instructions : str
            Optional instruction text printed on the answer sheet.

        Returns
        -------
        ExamTemplate
            A freshly created template with no answers set yet.

        Raises
        ------
        ValueError
            If any parameter is outside the allowed range.
        """
        if not title or not title.strip():
            raise ValueError("Template title must not be empty.")
        if not (1 <= num_questions <= MAX_QUESTIONS):
            raise ValueError(f"num_questions must be between 1 and {MAX_QUESTIONS}.")
        if not (2 <= num_options <= 5):
            raise ValueError("num_options must be between 2 and 5.")

        option_labels = list(SUPPORTED_OPTIONS[:num_options])

        return ExamTemplate(
            id=str(uuid.uuid4()),
            title=title.strip(),
            num_questions=num_questions,
            num_options=num_options,
            option_labels=option_labels,
            answer_key={},
            instructions=instructions.strip(),
            created_at=datetime.now(timezone.utc).isoformat(),
            schema_version=SCHEMA_VERSION,
        )

    def set_answer_key(
        self,
        template: ExamTemplate,
        answers: Dict[str, str],
    ) -> ExamTemplate:
        """
        Assign an answer key to an existing template.

        Parameters
        ----------
        template : ExamTemplate
            The template to update.
        answers : dict[str, str]
            Mapping of question number (1-based string) → option label.
            Partial keys are accepted; questions not provided remain blank.

        Returns
        -------
        ExamTemplate
            The same template object with its answer_key updated.

        Raises
        ------
        ValueError
            If any answer value is not in the template's option_labels, or
            if any key is out of the valid question range.
        """
        normalised: Dict[str, str] = {}
        for q_str, ans in answers.items():
            q = int(q_str)
            if not (1 <= q <= template.num_questions):
                raise ValueError(
                    f"Question number {q} is out of range "
                    f"(1–{template.num_questions})."
                )
            ans_upper = str(ans).upper()
            if ans_upper not in template.option_labels:
                raise ValueError(
                    f"Answer '{ans}' for question {q} is not in "
                    f"option labels {template.option_labels}."
                )
            normalised[str(q)] = ans_upper

        template.answer_key = normalised
        return template

    def validate_template(
        self, template: ExamTemplate
    ) -> Tuple[bool, List[str]]:
        """
        Run a full validation pass on a template.

        Parameters
        ----------
        template : ExamTemplate
            The template to validate.

        Returns
        -------
        (is_valid, errors) : tuple[bool, list[str]]
            ``is_valid`` is True when ``errors`` is empty.
        """
        errors: List[str] = []

        # Title
        if not template.title or not template.title.strip():
            errors.append("Template title must not be empty.")

        # Question count
        if not (1 <= template.num_questions <= MAX_QUESTIONS):
            errors.append(
                f"num_questions ({template.num_questions}) must be between 1 and {MAX_QUESTIONS}."
            )

        # Option count
        if not (2 <= template.num_options <= 5):
            errors.append(
                f"num_options ({template.num_options}) must be between 2 and 5."
            )

        # Option labels
        if len(template.option_labels) != template.num_options:
            errors.append(
                f"option_labels length ({len(template.option_labels)}) "
                f"does not match num_options ({template.num_options})."
            )
        for label in template.option_labels:
            if label not in SUPPORTED_OPTIONS:
                errors.append(
                    f"Option label '{label}' is not in supported options "
                    f"{SUPPORTED_OPTIONS}."
                )

        # Answer key coverage
        for q_str, ans in template.answer_key.items():
            try:
                q = int(q_str)
            except ValueError:
                errors.append(
                    f"Answer key contains non-integer question key: '{q_str}'."
                )
                continue
            if not (1 <= q <= template.num_questions):
                errors.append(
                    f"Answer key question {q} is out of range "
                    f"(1–{template.num_questions})."
                )
            if ans not in template.option_labels:
                errors.append(
                    f"Answer key value '{ans}' for question {q} is not in "
                    f"option labels {template.option_labels}."
                )

        # Schema version
        if template.schema_version != SCHEMA_VERSION:
            errors.append(
                f"Schema version mismatch: template has "
                f"'{template.schema_version}', expected '{SCHEMA_VERSION}'."
            )

        return (len(errors) == 0, errors)

    def export_to_json(
        self,
        template: ExamTemplate,
        filepath: Optional[str | Path] = None,
    ) -> str:
        """
        Serialise a template to a JSON file.

        Parameters
        ----------
        template : ExamTemplate
            The template to export.
        filepath : str or Path, optional
            Destination file path.  Defaults to
            ``<TEMPLATES_DIR>/<template.id>.json``.

        Returns
        -------
        str
            Absolute path of the written JSON file.
        """
        if filepath is None:
            filepath = TEMPLATES_DIR / f"{template.id}.json"

        filepath = Path(filepath)
        filepath.parent.mkdir(parents=True, exist_ok=True)

        data = self._template_to_dict(template)
        filepath.write_text(
            json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return str(filepath.resolve())

    def import_from_json(self, filepath: str | Path) -> ExamTemplate:
        """
        Load a template from a JSON file.

        Parameters
        ----------
        filepath : str or Path
            Path to the JSON file.

        Returns
        -------
        ExamTemplate

        Raises
        ------
        FileNotFoundError
            If the file does not exist.
        ValueError
            If the file content cannot be parsed or is missing required fields.
        """
        filepath = Path(filepath)
        if not filepath.exists():
            raise FileNotFoundError(f"Template file not found: {filepath}")

        raw = filepath.read_text(encoding="utf-8")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in template file: {exc}") from exc

        return self.import_from_dict(data)

    def import_from_dict(self, data: dict) -> ExamTemplate:
        """
        Reconstruct an ExamTemplate from a plain dictionary.

        Parameters
        ----------
        data : dict
            Dictionary as produced by ``export_to_json`` / the JSON schema.

        Returns
        -------
        ExamTemplate

        Raises
        ------
        ValueError
            If required keys are absent.
        """
        required_keys = {
            "id", "title", "num_questions", "num_options",
            "option_labels", "answer_key", "instructions",
            "created_at", "schema_version",
        }
        missing = required_keys - set(data.keys())
        if missing:
            raise ValueError(
                f"Template dictionary is missing required keys: {missing}"
            )

        return ExamTemplate(
            id=data["id"],
            title=data["title"],
            num_questions=int(data["num_questions"]),
            num_options=int(data["num_options"]),
            option_labels=list(data["option_labels"]),
            answer_key={str(k): str(v) for k, v in data["answer_key"].items()},
            instructions=data.get("instructions", ""),
            created_at=data["created_at"],
            schema_version=data["schema_version"],
        )

    def get_default_template(self) -> ExamTemplate:
        """
        Return a ready-to-use template with 20 questions, 5 options (A-E),
        and a mixed answer key that cycles through the available options.

        Returns
        -------
        ExamTemplate
        """
        template = self.create_template(
            title="Default Exam Template",
            num_questions=20,
            num_options=5,
            instructions=(
                "Gunakan pensil 2B. Isi bulatan sepenuhnya. "
                "Hapus bersih jika ingin mengubah jawaban."
            ),
        )

        cycling_options = list(SUPPORTED_OPTIONS[:5])
        answers = {
            str(q): cycling_options[(q - 1) % len(cycling_options)]
            for q in range(1, template.num_questions + 1)
        }
        return self.set_answer_key(template, answers)

    def list_templates(
        self, directory: Optional[str | Path] = None
    ) -> List[dict]:
        """
        Enumerate all JSON template files in a directory.

        Parameters
        ----------
        directory : str or Path, optional
            Directory to search.  Defaults to ``TEMPLATES_DIR``.

        Returns
        -------
        list[dict]
            Each entry contains ``id``, ``title``, ``num_questions``,
            ``num_options``, ``created_at``, and ``filepath`` keys.
            Files that cannot be parsed are silently skipped.
        """
        directory = Path(directory) if directory else TEMPLATES_DIR
        results: List[dict] = []

        for json_file in sorted(directory.glob("*.json")):
            try:
                data = json.loads(json_file.read_text(encoding="utf-8"))
                results.append(
                    {
                        "id": data.get("id", ""),
                        "title": data.get("title", ""),
                        "num_questions": data.get("num_questions", 0),
                        "num_options": data.get("num_options", 0),
                        "created_at": data.get("created_at", ""),
                        "filepath": str(json_file.resolve()),
                    }
                )
            except Exception:
                # Skip corrupted / unrelated JSON files.
                continue

        return results

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _template_to_dict(template: ExamTemplate) -> dict:
        """Convert an ExamTemplate to a plain dictionary for JSON serialisation."""
        return {
            "id": template.id,
            "title": template.title,
            "num_questions": template.num_questions,
            "num_options": template.num_options,
            "option_labels": template.option_labels,
            "answer_key": template.answer_key,
            "instructions": template.instructions,
            "created_at": template.created_at,
            "schema_version": template.schema_version,
        }
