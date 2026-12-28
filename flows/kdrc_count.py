"""Count the violations in a KLayout report database, by rule."""
import re, sys
from collections import Counter
t = open(sys.argv[1]).read()
items = re.findall(r"<item>.*?<category>'?([^<']+)'?</category>", t, re.S)
c = Counter(items)
print(sum(c.values()), dict(c.most_common(25)))
