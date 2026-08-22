from __future__ import annotations

from experience_control.core.models import TaskBrief
from experience_control.feedback.contribution_reviewer import ContributionItem
from experience_control.feedback.leakage_sanitizer import LeakageSanitizer
from experience_control.feedback.reflection_writer import ReflectionUpdate
from experience_control.storage.sidecar_store import SidecarSnapshot, SidecarStore


class FeedbackUpdatePolicy:
    def __init__(self, store: SidecarStore, sanitizer: LeakageSanitizer | None = None):
        self.store = store
        self.sanitizer = sanitizer or LeakageSanitizer()

    def apply(
        self,
        task: TaskBrief,
        review: ContributionItem,
        update: ReflectionUpdate,
        *,
        reference_answer: str | None = None,
    ) -> SidecarSnapshot:
        if update.memory_id != review.memory_id:
            raise ValueError("reflection update and review memory IDs do not match")
        if review.label == "有帮助":
            priority_delta = max(0, update.priority_delta)
        elif review.label == "无明显作用":
            priority_delta = min(0, update.priority_delta)
        elif review.label == "造成误导":
            priority_delta = -1
        else:
            raise ValueError(f"unsupported review label: {review.label}")

        text_values = [update.usage_note]
        text_values.extend(relation.note for relation in update.relations)
        forbidden = [task.raw_question]
        if reference_answer is not None:
            forbidden.append(reference_answer)
        self.sanitizer.validate(text_values, forbidden_texts=forbidden)
        return self.store.append(
            update.memory_id,
            usage_notes=(update.usage_note,),
            priority_delta=priority_delta,
            relations=update.relations,
            provenance={"task_id": task.task_id, "review_label": review.label},
        )
