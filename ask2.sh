python3 ask.py "$@" | python3 -c "
import sys,re,json
t=sys.stdin.read()
for blk in t.split('## ')[1:]:
  head,_,rest=blk.partition('\n')
  m=re.search(r'reply\\\\\": \\\\\"(.*?)\\\\\"\\\\n', rest)
  print('Q', head); print('A', m.group(1) if m else rest[:800]); print()
"
