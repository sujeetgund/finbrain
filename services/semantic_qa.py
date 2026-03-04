from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, TypedDict
from uuid import UUID

from langchain_core.prompts import ChatPromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from categories import TransactionCategory
from config import settings
from models.transaction import Transaction


@dataclass
class SemanticMatch:
    id: UUID
    transaction_date: str
    payee: str
    category: str
    type: str
    amount: Decimal
    upi_id: str
    score: float


class QuestionConstraintsModel(BaseModel):
    category: TransactionCategory | None = Field(
        default=None,
        description="Transaction category constraint if present in the question",
    )
    start_date: date | None = Field(
        default=None,
        description="Inclusive start date constraint in YYYY-MM-DD format",
    )
    end_date: date | None = Field(
        default=None,
        description="Inclusive end date constraint in YYYY-MM-DD format",
    )


class UsefulTransactionSelectionModel(BaseModel):
    transaction_ids: list[str] = Field(
        default_factory=list,
        description="Subset of candidate transaction IDs that are useful for answering",
    )


class SemanticQAState(TypedDict):
    question: str
    db: Session
    query_embedding: list[float]
    constraints: QuestionConstraintsModel
    retrieved_matches: list[SemanticMatch]
    matches: list[SemanticMatch]
    answer: str


_QA_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You answer questions about personal transactions using only provided context. "
            "If context is insufficient, state that explicitly.",
        ),
        (
            "human",
            "Question: {question}\n\nRetrieved transactions:\n{context}",
        ),
    ]
)

_CONSTRAINT_EXTRACTION_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "Extract optional transaction filters from the user question. "
            "Only include category, start_date, and end_date when clearly implied. "
            "If not present, return null values.",
        ),
        ("human", "Question: {question}"),
    ]
)

_USEFUL_CONTEXT_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You select only transactions directly useful for answering the question. "
            "Return only IDs from the provided candidates.",
        ),
        (
            "human",
            "Question: {question}\n\nCandidates:\n{candidates}",
        ),
    ]
)


def _get_qa_llm() -> ChatGoogleGenerativeAI:
    if not settings.google_api_key:
        raise RuntimeError("GOOGLE_API_KEY is required for semantic QA")

    return ChatGoogleGenerativeAI(
        model=settings.qa_model,
        temperature=0,
        google_api_key=settings.google_api_key,
    )


def _embed_question_node(state: SemanticQAState) -> dict[str, list[float]]:
    if not settings.google_api_key:
        raise RuntimeError("GOOGLE_API_KEY is required for semantic QA")

    embedder = GoogleGenerativeAIEmbeddings(
        model=settings.embedding_model,
        google_api_key=settings.google_api_key,
        output_dimensionality=settings.embedding_dimension,
    )
    query_embedding = embedder.embed_query(state["question"])
    if len(query_embedding) != settings.embedding_dimension:
        raise ValueError(
            f"Expected embedding dimension {settings.embedding_dimension}, got {len(query_embedding)}"
        )

    return {"query_embedding": query_embedding}


def _extract_constraints_node(
    state: SemanticQAState,
) -> dict[str, QuestionConstraintsModel]:
    llm = _get_qa_llm()
    chain = _CONSTRAINT_EXTRACTION_PROMPT | llm.with_structured_output(
        QuestionConstraintsModel
    )
    constraints = chain.invoke({"question": state["question"]})
    return {"constraints": constraints}


def _retrieve_matches_node(state: SemanticQAState) -> dict[str, list[SemanticMatch]]:
    db = state["db"]
    query_embedding = state["query_embedding"]
    constraints = state["constraints"]

    distance = Transaction.embedding.cosine_distance(query_embedding)
    query = select(Transaction, distance.label("distance")).where(
        Transaction.embedding.is_not(None)
    )

    if constraints.category:
        query = query.where(Transaction.category == constraints.category.value)
    if constraints.start_date:
        start_at = datetime.combine(constraints.start_date, time.min)
        query = query.where(Transaction.transaction_date >= start_at)
    if constraints.end_date:
        end_at = datetime.combine(constraints.end_date, time.max)
        query = query.where(Transaction.transaction_date <= end_at)

    rows = db.execute(
        query.order_by(distance.asc()).limit(settings.semantic_qa_retrieval_limit)
    ).all()

    retrieved_matches: list[SemanticMatch] = []
    for row, raw_distance in rows:
        similarity = 1.0 - float(raw_distance)
        if similarity < 0:
            similarity = 0.0

        retrieved_matches.append(
            SemanticMatch(
                id=row.id,
                transaction_date=row.transaction_date.isoformat(),
                payee=row.payee,
                category=row.category,
                type=row.type,
                amount=row.amount,
                upi_id=row.upi_id,
                score=round(similarity, 6),
            )
        )

    return {"retrieved_matches": retrieved_matches}


def _select_useful_matches_node(
    state: SemanticQAState,
) -> dict[str, list[SemanticMatch]]:
    candidates = state["retrieved_matches"]
    if not candidates:
        return {"matches": []}

    llm = _get_qa_llm()
    candidate_payload = [
        {
            "id": str(match.id),
            "transaction_date": match.transaction_date,
            "payee": match.payee,
            "category": match.category,
            "type": match.type,
            "amount": str(match.amount),
            "upi_id": match.upi_id,
            "score": match.score,
        }
        for match in candidates
    ]

    chain = _USEFUL_CONTEXT_PROMPT | llm.with_structured_output(
        UsefulTransactionSelectionModel
    )
    selection = chain.invoke(
        {
            "question": state["question"],
            "candidates": candidate_payload,
        }
    )

    selected_ids = set(selection.transaction_ids)
    useful_matches = [match for match in candidates if str(match.id) in selected_ids]

    return {"matches": useful_matches}


def _answer_node(state: SemanticQAState) -> dict[str, str]:
    llm = _get_qa_llm()
    context = [
        {
            "transaction_date": match.transaction_date,
            "payee": match.payee,
            "category": match.category,
            "type": match.type,
            "amount": str(match.amount),
            "upi_id": match.upi_id,
            "score": match.score,
        }
        for match in state["matches"]
    ]

    chain = _QA_PROMPT | llm
    response = chain.invoke(
        {
            "question": state["question"],
            "context": context,
        }
    )

    return {"answer": response.content}


def _build_qa_graph():
    graph = StateGraph(SemanticQAState)
    graph.add_node("embed_question", _embed_question_node)
    graph.add_node("extract_constraints", _extract_constraints_node)
    graph.add_node("retrieve", _retrieve_matches_node)
    graph.add_node("select_useful", _select_useful_matches_node)
    graph.add_node("answer", _answer_node)
    graph.add_edge(START, "embed_question")
    graph.add_edge("embed_question", "extract_constraints")
    graph.add_edge("extract_constraints", "retrieve")
    graph.add_edge("retrieve", "select_useful")
    graph.add_edge("select_useful", "answer")
    graph.add_edge("answer", END)
    return graph.compile()


def answer_semantic_question(db: Session, question: str) -> dict[str, Any]:
    graph = _build_qa_graph()
    final_state = graph.invoke(
        {
            "question": question,
            "db": db,
            "query_embedding": [],
            "constraints": QuestionConstraintsModel(),
            "retrieved_matches": [],
            "matches": [],
            "answer": "",
        }
    )

    matches = final_state["matches"]
    return {
        "answer": final_state["answer"],
        "matches": [
            {
                "id": match.id,
                "transaction_date": match.transaction_date,
                "payee": match.payee,
                "category": match.category,
                "type": match.type,
                "amount": match.amount,
                "upi_id": match.upi_id,
                "score": match.score,
            }
            for match in matches
        ],
    }
