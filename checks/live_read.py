"""Optional read-only checks for existing fleet endpoints; no output of job names or routes."""
from studio.sources import *
from studio.core import PRINTERS
from concurrent.futures import ThreadPoolExecutor
def probe(item):
    key,src=item
    name=next((s for s in PRINTERS if s.casefold().replace(' ','-')==key),None)
    if not name:return
    try:
        row=poll_printer(name,src)
        return (row.state,sorted(k for k,v in row.data.items() if v is not None and v!=''))
    except Exception as ex:
        return type(ex).__name__,[]
if __name__=='__main__':
    with ThreadPoolExecutor(6) as pool:
        for r in pool.map(probe,existing().items()):
            if r:print(*r)

