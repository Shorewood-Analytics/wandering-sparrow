/* Candidate classifier for decoded headers + normalized plain text.
 * No networking, credential access, HTML/MIME parsing, or trust assertion.
 * Input: From and Subject headers, blank line, optional normalized text.
 * Output: TSV carrier, status, partial, email sender, tracking ID, shipper,
 *         verification requirement. Exit: 0 candidate, 1 no match, 2 invalid.
 */
#include <stdio.h>
#include <string.h>
#include <ctype.h>
#include <stddef.h>
enum { LINE=4096, FIELD=2048, LIMIT=524288 };
static int eq(const char *a,const char *b) {
    for(;*a&&*b;a++,b++) if(tolower((unsigned char)*a)!=tolower((unsigned char)*b))return 0;
    return !*a&&!*b;
}
static int starts(const char *s,const char *p) {
    for(;*p;s++,p++) if(!*s||tolower((unsigned char)*s)!=tolower((unsigned char)*p))return 0;
    return 1;
}
static int contains_ci(const char *s,const char *p){
    for(;*s;s++)if(starts(s,p))return 1;
    return 0;
}
static char *trim(char *s) {
    while(*s==' '||*s=='\t')s++;
    size_t n=strlen(s);while(n&&(s[n-1]==' '||s[n-1]=='\t'))s[--n]=0;return s;
}
static int line(char *s,size_t *left) {
    size_t n=0;int c;
    while((c=getchar())!=EOF){
        if(!*left)return -1;
        --*left;
        if(c=='\n')break;
        if(n+1>=LINE||!c||c==127||(c<32&&c!='\t'&&c!='\r'))return -1;
        s[n++]=(char)c;
    }
    if(c==EOF&&ferror(stdin))return -1;
    if(c==EOF&&!n)return 0;
    if(n&&s[n-1]=='\r')n--;
    s[n]=0;return strchr(s,'\r')?-1:1;
}
static int digits(const char *s,size_t n) {
    if(strlen(s)!=n)return 0;
    for(;*s;s++)if(*s<'0'||*s>'9')return 0;
    return 1;
}
static int ups(const char *s){
    if(strlen(s)!=18||!starts(s,"1Z"))return 0;
    for(size_t i=2;i<18;i++)if(!((s[i]>='0'&&s[i]<='9')||(s[i]>='A'&&s[i]<='Z')||(s[i]>='a'&&s[i]<='z')))return 0;
    return 1;
}
static int same_or_set(char *out,size_t cap,const char *v){
    if(strlen(v)>=cap||strchr(v,'\t'))return 0;
    if(*out)return eq(out,v);
    memcpy(out,v,strlen(v)+1);return 1;
}
static char *address(char *s){
    s=trim(s);char *a=strchr(s,'<'),*z=strchr(s,'>');
    if(a||z){if(!a||!z||z<a||strchr(a+1,'<')||strchr(z+1,'>')||*trim(z+1))return NULL;*z=0;s=trim(a+1);}
    if(strpbrk(s," \t,;<>\"()")||!strchr(s,'@'))return NULL;
    return s;
}
static const char *matched_status(const char *s,const char *const *prefix,const char *const *status,size_t n){
    for(size_t i=0;i<n;i++)if(starts(s,prefix[i]))return status[i];
    return NULL;
}
int main(void){
    char buf[LINE],from[FIELD]={0},subject[FIELD]={0},id[40]={0},shipper[160]={0};
    const char *carrier=NULL,*status=NULL,*sender=NULL;size_t left=LIMIT;
    int n,seenf=0,seens=0,partial=0,pending=0,ended=0;char *active=NULL;
    while((n=line(buf,&left))>0){
        if(!buf[0]){ended=1;break;}
        if(buf[0]==' '||buf[0]=='\t'){
            if(active){char *v=trim(buf);size_t a=strlen(active),b=strlen(v);if(a+b+2>FIELD)return 2;active[a++]=' ';memcpy(active+a,v,b+1);}
            continue;
        }
        char *colon=strchr(buf,':');if(!colon)return 2;*colon=0;char *value=trim(colon+1);active=NULL;
        if(eq(buf,"From")){if(seenf++)return 2;active=from;}
        if(eq(buf,"Subject")){if(seens++)return 2;active=subject;}
        if(active){if(strlen(value)>=FIELD)return 2;memcpy(active,value,strlen(value)+1);}
    }
    if(n<0||!ended||!seenf||!seens)return 2;
    sender=address(from);if(!sender)return 2;
    char *s=trim(subject);
    if(eq(sender,"trackingupdates@fedex.com")){
        carrier="fedex";if(starts(s,"Part of your shipment ")){partial=1;s+=strlen("Part of ");}
        const char *p[]={"Your shipment was delivered ","Your shipment is out for delivery today ","Your shipment is on the way ","Your shipment is scheduled for delivery tomorrow "};
        const char *v[]={"delivered","out_for_delivery","in_transit","scheduled"};
        status=matched_status(s,p,v,4);if(!status)return 1;
        char *tail=strrchr(s,' ');if(!tail||!digits(tail+1,12))return 2;
        memcpy(id,tail+1,13);
    }else if(eq(sender,"mcinfo@ups.com")){
        carrier="ups";
        const char *p[]={"Your UPS Package was delivered","UPS Update: Package Scheduled for Delivery Today","UPS Update: Package Scheduled for Delivery Tomorrow","UPS: Get Ready for Your Package!"};
        const char *v[]={"delivered","scheduled","scheduled","in_transit"};
        for(size_t i=0;i<4;i++)if(eq(s,p[i])){status=v[i];break;}
        if(!status)return 1;
    }else if(eq(sender,"auto-reply@tracking.usps.com")){
        carrier="usps";
        if(!starts(s,"USPS\xC2\xAE Expected Delivery ")&&!starts(s,"USPS Expected Delivery "))return 1;
        status="scheduled";char *tail=strrchr(s,' ');if(!tail||!digits(tail+1,22))return 2;
        memcpy(id,tail+1,23);
    }else if(eq(sender,"order-update@amazon.com")||eq(sender,"shipment-tracking@amazon.com")){
        carrier="amazon";const char *p[]={"Delivered ","Out for delivery ","Delivery update:"};
        const char *v[]={"delivered","out_for_delivery","update"};
        status=matched_status(s,p,v,3);if(!status)return 1;
    }else return 1;
    while((n=line(buf,&left))>0){
        char *v=trim(buf);if(!*v)continue;
        if(eq(carrier,"amazon"))continue; /* no verified tracking ID in sample */
        char *colon=NULL,*value=NULL;
        int label=0;
        const char *tracking_labels[]={"Tracking ID","Tracking Number"};
        for(size_t i=0;i<sizeof tracking_labels/sizeof tracking_labels[0];i++){
            size_t k=strlen(tracking_labels[i]);
            if(starts(v,tracking_labels[i])&&(v[k]==0||v[k]==':'||v[k]==' '||v[k]==9)){
                label=1;value=trim(v+k);
                if(*value==':')value=trim(value+1);
                break;
            }
        }
        if(!label){
            colon=strchr(v,':');
            if(colon){*colon=0;value=trim(colon+1);}
            label=!eq(carrier,"usps")&&(eq(v,"From")||eq(v,"Shipper"))?2:0;
        }
        if(label){
            if(pending)return 2;
            pending=label;
            if(!value||!*value)continue;
            v=value;
        }else if(colon)*colon=':';
        if(pending==2){
            if(ups(v)||digits(v,12)||digits(v,22)||strstr(v,"://")||contains_ci(v,"www.")||contains_ci(v,"mailto:")||!same_or_set(shipper,sizeof shipper,v))return 2;
        }else if(pending==1||(eq(carrier,"ups")&&ups(v))){
            int valid=eq(carrier,"fedex")?digits(v,12):eq(carrier,"usps")?digits(v,22):ups(v);
            if(!valid||!same_or_set(id,sizeof id,v))return 2;
        }
        pending=0;
    }
    if(n<0||pending)return 2;
    /* These are candidate labels, not proof of authenticity or delivery. */
    printf("%s\t%s\t%d\t%s\t%s\t%s\tverification_required\n",carrier,status,partial,sender,id,shipper);
    return (fflush(stdout)==EOF||ferror(stdout))?2:0;
}
