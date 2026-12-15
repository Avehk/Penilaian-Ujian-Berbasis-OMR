"""
OMR Exam Generator & Auto Grading System - Modules Package
"""
from modules.template_builder import TemplateBuilder, ExamTemplate
from modules.pdf_generator import PDFGenerator
from modules.image_preprocessing import ImagePreprocessor, PreprocessingResult
from modules.paper_detection import PaperDetector, DetectionResult
from modules.perspective_correction import PerspectiveCorrector, WarpResult
from modules.bubble_detection import BubbleDetector, BubbleReading, QuestionReading
from modules.nim_reader import NIMReader, NIMReading
from modules.grading import Grader, GradingResult
from modules.visualization import Visualizer
from modules.storage import StorageManager
from modules.pipeline import OMRPipeline, PipelineResult
from modules.report_generator import ReportGenerator

__all__ = [
    'TemplateBuilder', 'ExamTemplate',
    'PDFGenerator',
    'ImagePreprocessor', 'PreprocessingResult',
    'PaperDetector', 'DetectionResult',
    'PerspectiveCorrector', 'WarpResult',
    'BubbleDetector', 'BubbleReading', 'QuestionReading',
    'NIMReader', 'NIMReading',
    'Grader', 'GradingResult',
    'Visualizer',
    'StorageManager',
    'OMRPipeline', 'PipelineResult',
    'ReportGenerator',
]
