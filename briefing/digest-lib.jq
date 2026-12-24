# Deterministic prioritization of normalized recent mail, not a semantic summarizer.
# Input: {messages:[...],rules:{healthcare:[sender/domain],priority:[sender/domain]}}
def addr: type=="string" and length<=254 and test("^[A-Za-z0-9._+%-]+@[A-Za-z0-9.-]+$");
def textok($max): type=="string" and length<=$max and all(explode[]; .>=32 and .!=127);
def rule: type=="string" and length<=254 and (addr or test("^@[A-Za-z0-9.-]+$"));
def match_sender($rules;$email):
  ($email|ascii_downcase) as $a
  | any($rules[]; (. | ascii_downcase) as $r | if $r|startswith("@") then ($a|endswith($r)) else $a==$r end);
def clean($n): if length>$n then .[0:$n-1]+"…" else . end;
def action_word: test("(\\b(action required|please reply|please respond|please confirm|deadline|due date|appointment|reschedule|test results|referral|urgent|past due)\\b)";"i");
def valid:
  (.id|type=="string" and length>=1 and length<=256 and textok(256))
  and (.epoch|type=="number" and .>=0 and floor==.)
  and (.sender|addr) and (.subject|textok(400)) and (.preview|textok(1000))
  and (.bulk|type=="boolean") and (.important|type=="boolean") and (.direct|type=="boolean");
def rank_digest:
.rules as $r
| if ($r.healthcare|type)!="array" or ($r.priority|type)!="array" or ($r.healthcare|length)>256 or ($r.priority|length)>256 or (all($r.healthcare[], $r.priority[];rule)|not) then error("invalid rules") else . end
| if (.messages|type)!="array" or (.messages|length)>512 or (all(.messages[];valid)|not) then error("invalid or too many messages") else . end
| .messages
| map(. as $m
  | (match_sender($r.healthcare;$m.sender)) as $health
  | (match_sender($r.priority;$m.sender)) as $known
  | (($m.subject+" "+$m.preview)|action_word) as $action
  | .+{rank:(if $health then 1 elif $known then 2 elif ((.bulk|not) or .direct) and $action then 3 elif .direct or ((.bulk|not) and .important) then 4 elif .bulk then 6 else 5 end)})
| group_by(.id)
| map(if ([.[]|{sender:(.sender|ascii_downcase),subject}]|unique|length)>1 then error("conflicting duplicate message identity") else sort_by([.rank,-.epoch])|.[0] end)
| sort_by([.rank,-.epoch,.id])
| {healthcare:[.[]|select(.rank==1)|{sender,subject:(.subject|clean(140)),preview:(.preview|clean(180)),epoch}],
   priority:[.[]|select(.rank>=2 and .rank<=4)|{sender,subject:(.subject|clean(140)),preview:(.preview|clean(180)),epoch}],
   ordinary:[.[]|select(.rank==5)|{sender,subject:(.subject|clean(140)),epoch}],
   omitted_bulk_count:([.[]|select(.rank==6)]|length)};
