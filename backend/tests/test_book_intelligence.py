import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.services.book_intelligence import BookIntelligenceService, NormalizedQuery, BestMatchSelection
from app.schemas.models import Book
import uuid

@pytest.fixture
def mock_books():
    return [
        Book(
            id=uuid.uuid4(),
            title="Harry Potter and the Sorcerer's Stone",
            authors=["J.K. Rowling"],
            page_count=300,
            description="A boy discovers he is a wizard."
        ),
        Book(
            id=uuid.uuid4(),
            title="Harry Potter and the Chamber of Secrets",
            authors=["J.K. Rowling"],
            page_count=350,
            description="The second book."
        )
    ]

@pytest.mark.asyncio
@patch("app.services.book_intelligence.get_langchain_llm")
async def test_normalize_query_no_llm(mock_get_llm):
    mock_get_llm.return_value = None
    service = BookIntelligenceService()
    
    result = await service.normalize_query("harry potter 1")
    assert result is None

@pytest.mark.asyncio
@patch("app.services.book_intelligence.get_langchain_llm")
async def test_select_best_match_no_llm(mock_get_llm, mock_books):
    mock_get_llm.return_value = None
    service = BookIntelligenceService()
    
    result = await service.select_best_match("harry potter 1", mock_books)
    assert result == mock_books[0]

@pytest.mark.asyncio
@patch("app.services.book_intelligence.get_langchain_llm")
async def test_normalize_query_with_llm(mock_get_llm):
    mock_llm = MagicMock()
    mock_structured_llm = AsyncMock()
    # Setup the mock to return a pre-defined response from ainvoke
    mock_structured_llm.ainvoke.return_value = NormalizedQuery(
        normalized_query="Harry Potter and the Sorcerer's Stone",
        is_valid_book_query=True
    )
    mock_llm.with_structured_output.return_value = mock_structured_llm
    mock_get_llm.return_value = mock_llm
    
    service = BookIntelligenceService()
    result = await service.normalize_query("harry potter 1")
    
    assert result is not None
    assert result.normalized_query == "Harry Potter and the Sorcerer's Stone"
    assert result.is_valid_book_query is True
    # Verify the llm was called correctly
    mock_llm.with_structured_output.assert_called_once()
    mock_structured_llm.ainvoke.assert_called_once()


@pytest.mark.asyncio
@patch("app.services.book_intelligence.get_langchain_llm")
async def test_select_best_match_with_llm(mock_get_llm, mock_books):
    mock_llm = MagicMock()
    mock_structured_llm = AsyncMock()
    # Setup mock to choose the second book (index 1)
    mock_structured_llm.ainvoke.return_value = BestMatchSelection(selected_index=1)
    mock_llm.with_structured_output.return_value = mock_structured_llm
    mock_get_llm.return_value = mock_llm
    
    service = BookIntelligenceService()
    result = await service.select_best_match("the second harry potter book", mock_books)
    
    assert result == mock_books[1]
    mock_llm.with_structured_output.assert_called_once()
    mock_structured_llm.ainvoke.assert_called_once()
