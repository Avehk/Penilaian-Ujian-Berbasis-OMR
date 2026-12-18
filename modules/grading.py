"""
Grading module. Compares recognized answers with answer key.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Dict
import logging
from modules.bubble_detection import QuestionReading
from modules.nim_reader import NIMReading
from modules.config import NIM_NUM_DIGITS

logger = logging.getLogger(__name__)

@dataclass
class QuestionResult:
    question_num: int
    correct_answer: str
    student_answer: Optional[str]
    is_correct: bool
    status: str  # 'correct', 'incorrect', 'blank', 'multiple', 'uncertain'
    confidence: float
    fill_densities: List[float]
    manually_corrected: bool = False
    original_answer: Optional[str] = None  # Before manual correction

@dataclass
class GradingResult:
    nim: str
    exam_title: str
    total_questions: int
    correct: int
    incorrect: int
    blank: int
    multiple: int
    uncertain: int
    score: float
    percentage: float
    question_results: List[QuestionResult]
    nim_reading: Optional[NIMReading] = None
    processing_status: str = 'success'
    error_message: str = ''
    manually_corrected_count: int = 0
    source_image: str = ''

class Grader:
    def __init__(self, scoring_rules: Optional[Dict] = None):
        self.scoring = scoring_rules or {
            'correct': 1.0,
            'incorrect': 0.0,
            'blank': 0.0,
            'multiple': 0.0,
            'uncertain': 0.0
        }

    def grade(self, template, question_readings: List[QuestionReading],
              nim_reading: NIMReading, source_image: str = '') -> GradingResult:
        """Grade recognized answers against template answer key."""
        answer_key = template.answer_key   # dict: {1: 'A', 2: 'B', ...}
        option_labels = template.option_labels

        question_results = []
        correct = incorrect = blank = multiple = uncertain = 0
        total_score = 0.0

        for q_reading in question_readings:
            q_num = q_reading.question_num
            # Support both int and string keys
            correct_ans = answer_key.get(q_num) or answer_key.get(str(q_num)) or ''
            student_ans = q_reading.selected_option

            if q_reading.status == 'valid':
                if student_ans == correct_ans:
                    q_status = 'correct'
                    correct += 1
                    total_score += self.scoring['correct']
                else:
                    q_status = 'incorrect'
                    incorrect += 1
                    total_score += self.scoring['incorrect']
            elif q_reading.status == 'blank':
                q_status = 'blank'
                blank += 1
                total_score += self.scoring['blank']
            elif q_reading.status == 'multiple':
                q_status = 'multiple'
                multiple += 1
                total_score += self.scoring['multiple']
            else:
                q_status = 'uncertain'
                uncertain += 1
                total_score += self.scoring['uncertain']

            question_results.append(QuestionResult(
                question_num=q_num,
                correct_answer=correct_ans,
                student_answer=student_ans,
                is_correct=(q_status == 'correct'),
                status=q_status,
                confidence=q_reading.confidence,
                fill_densities=q_reading.fill_densities
            ))

        total_q = len(question_results)
        max_score = total_q * self.scoring['correct']
        percentage = (total_score / max_score * 100) if max_score > 0 else 0.0

        nim_str = nim_reading.nim_string if nim_reading else '?' * NIM_NUM_DIGITS

        return GradingResult(
            nim=nim_str,
            exam_title=template.title,
            total_questions=total_q,
            correct=correct,
            incorrect=incorrect,
            blank=blank,
            multiple=multiple,
            uncertain=uncertain,
            score=total_score,
            percentage=round(percentage, 2),
            question_results=question_results,
            nim_reading=nim_reading,
            processing_status='success',
            source_image=source_image
        )

    def apply_manual_correction(self, grading_result: GradingResult,
                                question_num: int, corrected_answer: Optional[str],
                                template) -> GradingResult:
        """Apply a manual correction to a question result and recalculate score."""
        for qr in grading_result.question_results:
            if qr.question_num == question_num:
                if not qr.manually_corrected:
                    qr.original_answer = qr.student_answer
                qr.student_answer = corrected_answer
                qr.manually_corrected = True
                correct_ans = template.answer_key.get(question_num) or template.answer_key.get(str(question_num)) or ''
                if corrected_answer == correct_ans:
                    qr.status = 'correct'
                    qr.is_correct = True
                elif corrected_answer is None:
                    qr.status = 'blank'
                    qr.is_correct = False
                else:
                    qr.status = 'incorrect'
                    qr.is_correct = False
                break

        # Recalculate totals
        correct = incorrect = blank = multiple = uncertain = 0
        total_score = 0.0
        manual_count = 0
        for qr in grading_result.question_results:
            if qr.manually_corrected:
                manual_count += 1
            if qr.status == 'correct':
                correct += 1
                total_score += self.scoring['correct']
            elif qr.status == 'incorrect':
                incorrect += 1
            elif qr.status == 'blank':
                blank += 1
            elif qr.status == 'multiple':
                multiple += 1
            elif qr.status == 'uncertain':
                uncertain += 1

        max_score = grading_result.total_questions * self.scoring['correct']
        percentage = (total_score / max_score * 100) if max_score > 0 else 0.0

        grading_result.correct = correct
        grading_result.incorrect = incorrect
        grading_result.blank = blank
        grading_result.multiple = multiple
        grading_result.uncertain = uncertain
        grading_result.score = total_score
        grading_result.percentage = round(percentage, 2)
        grading_result.manually_corrected_count = manual_count

        return grading_result
