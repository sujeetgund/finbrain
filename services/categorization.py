from typing import Any, TypedDict

from langchain_core.prompts import ChatPromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from categories import CANONICAL_CATEGORIES, TransactionCategory
from config import settings


class CategoryItem(BaseModel):
    index: int = Field(description="Index of the transaction in the input list")
    category: TransactionCategory = Field(description="Canonical category")


class CategoryBatch(BaseModel):
    items: list[CategoryItem] = Field(
        description="Category assignment for each transaction"
    )


class CategorizationState(TypedDict):
    transactions: list[dict[str, Any]]
    categories_by_index: dict[int, str]


_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are a financial categorization assistant. "
            "Classify each transaction into exactly one canonical category. "
            "Always use one of: {categories}. "
            "If uncertain, use 'other'.",
        ),
        (
            "human",
            "Categorize all transactions below and return one item per transaction index.\n"
            "Transactions JSON:\n{transactions_json}",
        ),
    ]
)


def _categorize_node(state: CategorizationState) -> dict[str, dict[int, str]]:
    if not settings.google_api_key:
        raise RuntimeError("GOOGLE_API_KEY is required for category labeling")

    llm = ChatGoogleGenerativeAI(
        model=settings.categorization_model,
        temperature=0,
        google_api_key=settings.google_api_key,
    )
    chain = _PROMPT | llm.with_structured_output(CategoryBatch)
    response = chain.invoke(
        {
            "categories": ", ".join(CANONICAL_CATEGORIES),
            "transactions_json": state["transactions"],
        }
    )

    categories_by_index: dict[int, str] = {}
    for item in response.items:
        categories_by_index[item.index] = item.category.value

    return {"categories_by_index": categories_by_index}


def _build_categorization_graph():
    graph = StateGraph(CategorizationState)
    graph.add_node("categorize", _categorize_node)
    graph.add_edge(START, "categorize")
    graph.add_edge("categorize", END)
    return graph.compile()


def label_categories_for_transactions(transactions: list[dict[str, Any]]) -> list[str]:
    if not transactions:
        return []

    graph = _build_categorization_graph()
    state = graph.invoke(
        {
            "transactions": transactions,
            "categories_by_index": {},
        }
    )

    categories_by_index = state.get("categories_by_index", {})
    return [
        categories_by_index.get(index, TransactionCategory.other.value)
        for index in range(len(transactions))
    ]
