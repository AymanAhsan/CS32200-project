"""Records of the Smart Bookstore: report Figure 1.1 plus the revised E/R diagram.

Behaviour (checkout, moderation, rating averages) belongs to later phases.
A visitor is not logged in and nothing is stored for them, so their records
carry ``user_id = None``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import ClassVar
from uuid import uuid4

from core import config

VS, RC, VC, SU = "VS", "RC", "VC", "SU"
ROLE_RANK = {VS: 0, RC: 1, VC: 2, SU: 3}

ACTIVE, SUSPENDED = "active", "suspended"
BALANCE, WARNINGS = "balance", "warnings"  # suspend reasons
SHOWN, BLOCKED = "shown", "blocked"  # comment status
VIEW, PURCHASE = "view", "purchase"  # activity kind
COVER, FIGURE = "cover", "figure"  # book image kind
FACE, VOICE = "face", "voice"  # biometric sample kind
VIA_RAG, VIA_LLM = "RAG", "LLM"


def new_id(prefix: str) -> str:
    return f"{prefix}{uuid4().hex[:12]}"


def now() -> datetime:
    return datetime.now().replace(microsecond=0)


# --- Users --------------------------------------------------------------------


@dataclass
class User:
    role: ClassVar[str] = VS
    user_id: str
    name: str


@dataclass
class SuperUser(User):
    role: ClassVar[str] = SU


@dataclass
class RegisteredCustomer(User):
    role: ClassVar[str] = RC
    balance: float = 0.0
    warnings: int = 0
    purchase_count: int = 0
    amount_paid: float = 0.0
    status: str = ACTIVE
    suspend_reason: str | None = None

    def is_suspended(self) -> bool:
        return self.status == SUSPENDED


@dataclass
class VIPCustomer(RegisteredCustomer):
    role: ClassVar[str] = VC
    discount: ClassVar[float] = config.VIP_DISCOUNT

    def apply_discount(self, cost: float) -> float:
        return round(cost * (1 - self.discount), 2)


USER_CLASSES: dict[str, type[User]] = {
    SU: SuperUser,
    RC: RegisteredCustomer,
    VC: VIPCustomer,
}


# --- Catalogue and sales ------------------------------------------------------


@dataclass
class Book:
    book_id: str
    title: str
    author: str
    category: str
    pub_date: date | None
    description: str
    price: float
    pub_date_estimated: bool = False
    # Filled from images.json by the Store; not written to books.json.
    cover_path: str | None = None
    figure_paths: list[str] = field(default_factory=list)


@dataclass
class BookImage:
    book_id: str
    image_no: int  # unique within one book
    kind: str  # cover | figure
    file_path: str  # relative to the data directory
    model_id: str | None = None  # model that embedded it


@dataclass
class Order:
    user_id: str
    book_ids: list[str]
    subtotal: float
    discount: float
    fine: float
    amount_paid: float
    time: datetime = field(default_factory=now)
    unit_prices: list[float] = field(default_factory=list)  # matches book_ids
    order_id: str = field(default_factory=lambda: new_id("o"))


@dataclass
class Rating:
    user_id: str | None
    book_id: str
    stars: int
    is_purchaser: bool = False
    rating_id: str = field(default_factory=lambda: new_id("r"))


@dataclass
class Comment:
    user_id: str | None
    book_id: str
    text: str
    status: str = SHOWN
    time: datetime = field(default_factory=now)
    taboo_hits: dict[str, int] = field(default_factory=dict)  # word -> count
    comment_id: str = field(default_factory=lambda: new_id("c"))


@dataclass
class Activity:
    user_id: str | None
    book_id: str
    kind: str  # view | purchase
    time: datetime = field(default_factory=now)
    activity_id: str = field(default_factory=lambda: new_id("a"))


# --- Store-wide records -------------------------------------------------------


@dataclass
class FinanceSummary:
    total_sales: float = 0.0
    order_count: int = 0
    fines_collected: float = 0.0
    summary_id: str = "store"

    def add_sale(self, order: Order) -> None:
        self.total_sales = round(self.total_sales + order.amount_paid, 2)
        self.order_count += 1
        self.fines_collected = round(self.fines_collected + order.fine, 2)


@dataclass
class TabooList:
    words: set[str] = field(default_factory=set)  # lowercase


@dataclass
class BookLists:
    no_order: list[str] = field(default_factory=list)  # book ids
    to_order: list[str] = field(default_factory=list)


# --- Chat, documents, biometrics, models --------------------------------------


@dataclass
class ChatMessage:
    user_id: str | None
    role_at_time: str
    question: str
    answer: str
    answered_via: str  # CATALOGUE | RAG | LLM
    top_score: float = 0.0
    # Each entry: {"doc_id": str, "chunk_no": int, "similarity": float}
    retrieved: list[dict] = field(default_factory=list)
    model_id: str | None = None  # model that generated the answer
    time: datetime = field(default_factory=now)
    message_id: str = field(default_factory=lambda: new_id("m"))
    catalogue_book_id: str | None = None


@dataclass
class StoreDocument:
    doc_id: str
    title: str
    file_path: str  # relative to the data directory
    min_role: str = VS


@dataclass
class DocChunk:
    doc_id: str
    chunk_no: int  # unique within one document
    text: str
    model_id: str | None = None  # model that embedded it; vector lives in .npy


@dataclass
class BiometricSample:
    user_id: str
    sample_no: int  # unique within one user
    kind: str  # face | voice
    file_path: str  # relative to the data directory
    captured_at: datetime = field(default_factory=now)


@dataclass
class AIModel:
    model_id: str
    name: str
    task: str
    file_path: str = ""
    trained_at: datetime | None = None
    version: str = "1"
    # Each entry: "<user_id>:<sample_no>"
    trained_on: list[str] = field(default_factory=list)
