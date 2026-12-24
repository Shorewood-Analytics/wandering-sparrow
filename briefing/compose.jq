# Strict rendering, no network, no implicit truncation of required notices.
def clean: type=="string" and length>0 and length<=550 and test("[^\\s]") and all(explode[]; .>=32 and (.<127 or .>159) and .!=1564 and .!=8206 and .!=8207 and (.<8234 or .>8238) and (.<8294 or .>8297));
def urlok: type=="string" and length<=2048 and (test("^https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:[/?#][A-Za-z0-9._~:/?#@!$&'()*+,;=%-]*)?$") or test("^tel:\\+?[0-9]{3,18}$"));
def section: IN("calendar","parcel","healthcare","task","weather");
def rowok: (.kind|section) and (.text|clean) and (.url==null or (.url|urlok));
def order: if .=="calendar" then 0 elif .=="parcel" then 1 elif .=="healthcare" then 2 elif .=="task" then 3 else 4 end;
def htmlrow: if .url==null then (.text|@html) else "<a href=\"\(.url|@html)\">\(.text|@html)</a>" end;
if length!=1 then error("exactly one briefing envelope required") else .[0] end
| if (.date|clean|not) or (.greeting|clean|not) or (.signature|type)!="array" or (.signature|length)!=2 or (all(.signature[];clean)|not) or (.records|type)!="array" or (.records|length)>64 or (all(.records[];rowok)|not) then error("invalid normalized brief") else . end
| if ([.records[]|select(.kind=="task")]|length)>4 then error("must group task bullets before composing") else . end
| if ([.records[]|select(.kind=="weather")]|length)>1 then error("ambiguous weather records") else . end
| if (.records|length)==0 then {action:"noop"} else
  (.records|to_entries|sort_by([(.value.kind|order),.key])|map(.value)) as $rows
  | ([.date,.greeting]+[$rows[].text]+.signature) as $visible
  | ($visible|join("\n")) as $plain
  | ($plain|length) as $chars
  | ($plain|[scan("[^\\s]+")]|length) as $words
  | if $chars>550 or $words>75 then error("brief exceeds visible limit; regroup without dropping required notices") else
    {action:"render",characters:$chars,words:$words,plain:$plain,
     html:("<div style=\"font-size:18px;line-height:1.4\">"+([(.date|@html),(.greeting|@html)]+[$rows[]|htmlrow]+[.signature[]|@html]|join("<br>"))+"</div>")}
    end
  end
