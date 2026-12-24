/* Read public AirNow pipe-delimited files from stdin; never use a secret key. */
#include <curl/curl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <errno.h>
#include <time.h>
#include <stdint.h>
#include <inttypes.h>

enum { LINE=4096, MAX_INPUT=8388608, AGE_LIMIT=7200 };
static int read_line(char *out,size_t *budget){
    size_t n=0;int c;
    while((c=getchar())!=EOF){
        if(!*budget||n+1>=LINE||!c)return -1;
        --*budget;if(c=='\n')break;out[n++]=(char)c;
    }
    if(ferror(stdin))return -1;
    if(c==EOF&&!n)return 0;
    if(n&&out[n-1]=='\r')n--;
    out[n]=0;return 1;
}
static size_t split(char *s,char **f,size_t cap){
    size_t n=1;f[0]=s;
    while((s=strchr(s,'|'))!=NULL){*s++=0;if(n==cap)return cap+1;f[n++]=s;}
    return n;
}
static int safe(const char *s,size_t cap){
    if(!*s||strlen(s)>=cap)return 0;
    for(;*s;s++)if((unsigned char)*s<32||(unsigned char)*s==127)return 0;
    return 1;
}
static int numeric(const char *s,int lo,int hi,int *out){
    if(!*s||strlen(s)>9||strspn(s,"0123456789")!=strlen(s))return 0;
    long n=strtol(s,NULL,10);if(n<lo||n>hi)return 0;*out=(int)n;return 1;
}
static int coord(const char *s,double limit){
    if(!*s||strlen(s)>20||strspn(s,"0123456789+-.")!=strlen(s))return 0;
    char *end;errno=0;double v=strtod(s,&end);return !errno&&!*end&&isfinite(v)&&fabs(v)<=limit;
}
static time_t stamp(const char *d,const char *t,const char *z){
    int m,day,y,h,min,n=0;
    const char *months[]={"Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"};
    const int days[]={31,28,31,30,31,30,31,31,30,31,30,31};
    const char *zones[]={"EST","EDT","CST","CDT","MST","MDT","PST","PDT","AKST","AKDT","HST","AST","ADT","NST","NDT","UTC","GMT"};
    if(strlen(d)>10||strlen(d)<6||strlen(t)>5||strlen(t)<4||strspn(d,"0123456789/")!=strlen(d)||strspn(t,"0123456789:")!=strlen(t))return (time_t)-1;
    int known=0;for(size_t i=0;i<sizeof zones/sizeof zones[0];i++)if(!strcmp(z,zones[i]))known=1;
    if(!known||sscanf(d,"%2d/%2d/%4d%n",&m,&day,&y,&n)!=3||d[n]||m<1||m>12||day<1)return (time_t)-1;
    if(y>=0&&y<100)y+=2000;
    if(y<2000||y>2099||day>days[m-1]+(m==2&&y%4==0))return (time_t)-1;
    if(sscanf(t,"%2d:%2d%n",&h,&min,&n)!=2||t[n]||h<0||h>23||min<0||min>59)return (time_t)-1;
    char buf[80];int len=snprintf(buf,sizeof buf,"%02d %s %04d %02d:%02d:00 %s",day,months[m-1],y,h,min,z);
    return len<0||(size_t)len>=sizeof buf?(time_t)-1:curl_getdate(buf,NULL);
}
static const char *category(int q){
    return q<=50?"Good":q<=100?"Moderate":q<=150?"Unhealthy for Sensitive Groups":q<=200?"Unhealthy":q<=300?"Very Unhealthy":"Hazardous";
}
static const char *emoji(int q){
    return q<=50?"🟢":q<=100?"🟡":q<=150?"🟠":q<=200?"🔴":q<=300?"🟣":"🟤";
}
int main(int argc,char **argv){
    char line[LINE],*f[18];size_t budget=MAX_INPUT;int rc,found=0;
    if(argc==3&&!strcmp(argv[1],"zip")){
        int unused; if(strlen(argv[2])!=5||!numeric(argv[2],0,99999,&unused))return 2;
        char result[256]={0};
        while((rc=read_line(line,&budget))>0){
            size_t n=split(line,f,18);if(n<3||strcmp(f[2],argv[2]))continue;
            if(n!=5)return 2;
            if(found++||!safe(f[0],100)||strlen(f[1])!=2||!safe(f[1],3)||!coord(f[3],90)||!coord(f[4],180))return 2;
            int len=snprintf(result,sizeof result,"%s\t%s\t%s\t%s",f[0],f[1],f[3],f[4]);
            if(len<0||(size_t)len>=sizeof result)return 2;
        }
        if(rc<0)return 2;
        if(!found)return 1;
        puts(result);return (fflush(stdout)==EOF||ferror(stdout))?2:0;
    }
    if((argc!=4&&argc!=5)||strcmp(argv[1],"aqi")||!safe(argv[2],100)||!safe(argv[3],3)){
        fputs("usage: airnow-select zip ZIP | aqi AREA STATE [TEST_NOW_EPOCH]\n",stderr);return 2;
    }
    time_t now=time(NULL);
    if(argc==5){char *end;errno=0;intmax_t v=strtoimax(argv[4],&end,10);if(errno||!*argv[4]||*end||v<0)return 2;now=(time_t)v;if((intmax_t)now!=v)return 2;}
    if(now<0)return 2;
    struct reading{char pollutant[12];int aqi;} rows[12];
    size_t count=0;time_t latest=(time_t)-1;char date[16]={0},clock[12]={0},zone[12]={0};
    while((rc=read_line(line,&budget))>0){
        size_t n=split(line,f,18);if(n<8||strcmp(f[5],"O")||strcmp(f[7],argv[2]))continue;
        if(n<9)return 2;
        if(strcmp(f[8],argv[3]))continue;
        if(n!=17)return 2;
        int q;time_t when=stamp(f[1],f[2],f[3]);
        if(when<0||!numeric(f[12],0,500,&q)||strcmp(f[13],category(q))||!safe(f[11],12))return 2;
        if(when>now&&difftime(when,now)>300)return 2;
        if(when<latest)continue;
        if(when>latest){latest=when;count=0;memcpy(date,f[1],strlen(f[1])+1);memcpy(clock,f[2],strlen(f[2])+1);memcpy(zone,f[3],strlen(f[3])+1);}
        size_t i;for(i=0;i<count;i++)if(!strcmp(rows[i].pollutant,f[11]))break;
        if(i<count){if(rows[i].aqi!=q)return 2;continue;}
        if(count==sizeof rows/sizeof rows[0])return 2;
        memcpy(rows[count].pollutant,f[11],strlen(f[11])+1);rows[count++].aqi=q;
    }
    if(rc<0)return 2;
    if(!count||difftime(now,latest)>AGE_LIMIT){fputs("No fresh observed AirNow AQI for requested reporting area\n",stderr);return 1;}
    int max=0;for(size_t i=0;i<count;i++)if(rows[i].aqi>max)max=rows[i].aqi;
    printf("%s AQI %d (%s) — AirNow observed, preliminary; %s %s %s; %s, %s\n",emoji(max),max,category(max),date,clock,zone,argv[2],argv[3]);
    for(size_t i=0;i<count;i++)printf("  %s AQI %d\n",rows[i].pollutant,rows[i].aqi);
    return (fflush(stdout)==EOF||ferror(stdout))?2:0;
}
