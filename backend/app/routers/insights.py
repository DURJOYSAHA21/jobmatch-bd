from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.insights import market_insights

router = APIRouter(prefix="/insights", tags=["insights"])


@router.get("")
def get_insights(db: Session = Depends(get_db)):
    """What open jobs ask for: top skills, cities, remote vs on-site, job types, experience."""
    return market_insights(db)
