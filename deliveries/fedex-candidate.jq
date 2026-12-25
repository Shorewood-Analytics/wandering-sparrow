# Input from bounded MIME normalizer. Candidate only, no authorization.
# Delivery dates/time are recipient-local. Caller supplies message-local date for "today".
def abbrdate: capture("(?<month>[0-9]{1,2})/(?<day>[0-9]{1,2})/(?<year>[0-9]{4})") | "\(.year)-\(.month|tonumber|tostring|if length==1 then "0"+. else . end)-\(.day|tonumber|tostring|if length==1 then "0"+. else . end)";
def dateok: (try (.+"T00:00:00Z"|fromdateiso8601|todateiso8601|.[0:10]) catch null)==.;
def time24: capture("^(?<h>[0-9]{1,2}):(?<m>[0-9]{2})(?<ampm>am|pm)$";"i")
 | (.h|tonumber) as $h | (.m|tonumber) as $m
 | if $h<1 or $h>12 or $m>59 then error("invalid time") else . end
 | (($h%12)+(if (.ampm|ascii_downcase)=="pm" then 12 else 0 end)|tostring|if length==1 then "0"+. else . end) + ":" + .m;
if (.from|test("^(FedEx Delivery Manager )?<?trackingupdates@fedex\\.com>?$";"i")|not) then error("sender mismatch") else . end
| .subject as $subject
| ($subject|capture("^(?<partial>Part of )?(?<status>Your shipment was delivered|Your shipment is out for delivery today|Your shipment is on the way|Your shipment is scheduled for delivery tomorrow) (?<tracking>[0-9]{12})$";"i")) as $s
| (.text|gsub("\\s+";" ")) as $body
| ([ $body|scan("Tracking ID\\s*:?\\s*([0-9]{12})(?![0-9])";"i")|.[0] ]|unique) as $ids
| ([ $body|scan("Tracking ID(?![A-Za-z])";"i") ]|length) as $labels
| ([ $body|scan("Tracking ID\\s*:?\\s*[0-9]{12}(?![0-9])";"i") ]|length) as $valid_labels
| if ($ids|length)!=1 or $ids[0]!=$s.tracking or $labels!=$valid_labels then error("missing, malformed, or conflicting tracking ID") else . end
| ([ $body|scan("Estimated between\\s+([0-9]{1,2}:[0-9]{2}(?:am|pm))\\s+and\\s+([0-9]{1,2}:[0-9]{2}(?:am|pm))";"i") ]|unique) as $windows
| ([ $body|scan("(?:Estimated delivery date|Delivered Date)\\s+(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),?\\s+([0-9]{1,2}/[0-9]{1,2}/[0-9]{4})";"i")|.[0]|abbrdate ]|unique) as $dates
| if ($dates|length)>1 or ($windows|length)>1 then error("ambiguous estimate") else . end
| (if ($s.status|ascii_downcase)=="your shipment was delivered" then "delivered"
  elif ($s.status|ascii_downcase)=="your shipment is out for delivery today" then "out_for_delivery"
  else "scheduled" end) as $status
| if $status=="out_for_delivery" and ($message_local_date|dateok) and ($dates|length)==1 and $dates[0]!=$message_local_date then error("today contradicts explicit date")
  elif ($s.status|ascii_downcase)=="your shipment is scheduled for delivery tomorrow" and ($message_local_date|dateok) and ($dates|length)==1 and $dates[0]!=($message_local_date+"T00:00:00Z"|fromdateiso8601|.+86400|todateiso8601|.[0:10]) then error("tomorrow contradicts explicit date") else . end
| (if ($dates|length)==1 then $dates[0]
   elif $status=="out_for_delivery" and ($message_local_date|dateok) then $message_local_date
   elif ($s.status|ascii_downcase)=="your shipment is scheduled for delivery tomorrow" and ($message_local_date|dateok) then ($message_local_date+"T00:00:00Z"|fromdateiso8601|.+86400|todateiso8601|.[0:10])
   else null end) as $date
| if $date!=null and ($date|dateok|not) then error("invalid date") else . end
| {carrier:"fedex",tracking:$s.tracking,partial:($s.partial!=null),status:$status,date:$date,window:null,delivered_local:null,photo_candidates:[.attachments[]?|select(.type=="image/jpeg" and .disposition=="attachment")|{type,size,proof_verified:false}],verification_required:true} as $result
| if $status=="delivered" then
  ([ $body|scan("Delivered Date\\s+(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),?\\s+[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}\\s+([0-9]{1,2}:[0-9]{2}(?:am|pm))";"i")|.[0]|time24 ]|unique) as $actual
  | if ($actual|length)!=1 or $date==null then error("missing actual timestamp") else $result|.delivered_local=($date+"T"+$actual[0]+":00") end
  elif ($windows|length)==1 and $date!=null then
    ($windows[0]|map(time24)) as $w
    | if $w[1]<=$w[0] then error("ambiguous cross-midnight window") else $result|.window={start:($date+"T"+$w[0]+":00"),end:($date+"T"+$w[1]+":00")} end
  else $result end
