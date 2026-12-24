/* Select closest fresh raw observation for each pollutant, not a combined AQI. */
#include <curl/curl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>
#include <inttypes.h>
#include <errno.h>

enum { COLS=34, CELL=512, LINE=8192, LIMIT=8388608 };
static int number(const char *s,double *out){
    if(!*s||strlen(s)>32||strspn(s,"+-0123456789.eE")!=strlen(s))return 0;
    char *e;errno=0;*out=strtod(s,&e);return !errno&&!*e&&isfinite(*out);
}
static int safe(const char *s){if(!*s)return 0;for(;*s;s++)if((unsigned char)*s<32||(unsigned char)*s==127)return 0;return 1;}
static int read_line(char *s,size_t *budget){
    int c;size_t n=0;while((c=getchar())!=EOF){
        if(!*budget||!c||n+1>=LINE)return -1;
        --*budget;if(c=='\n')break;s[n++]=(char)c;
    }
    if(ferror(stdin))return -1;
    if(c==EOF&&!n)return 0;
    if(n&&s[n-1]=='\r')n--;
    s[n]=0;return 1;
}
static int csv(const char *s,char f[COLS][CELL]){
    for(size_t i=0;i<COLS;i++){
        size_t n=0;
        if(*s=='"'){s++;for(;;){
            if(!*s)return 0;
            if(*s=='"'){if(s[1]!='"'){s++;break;}s++;}
            if(n>=CELL-1)return 0;
            f[i][n++]=*s++;
        }}else while(*s&&*s!=','){if(*s=='"'||n>=CELL-1)return 0;f[i][n++]=*s++;}
        f[i][n]=0;
        if(i+1==COLS)return !*s;
        if(*s++!=',')return 0;
    }
    return 0;
}
static time_t stamp(const char *d,const char *t){
    int m,day,y,h,min,n=0;
    const char *months[]={"Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"};
    const int days[]={31,28,31,30,31,30,31,31,30,31,30,31};
    if(strlen(d)>10||strlen(t)>5||strspn(d,"0123456789/")!=strlen(d)||strspn(t,"0123456789:")!=strlen(t))return (time_t)-1;
    if(sscanf(d,"%2d/%2d/%4d%n",&m,&day,&y,&n)!=3||d[n]||m<1||m>12||day<1||y<2000||y>2099||day>days[m-1]+(m==2&&y%4==0))return (time_t)-1;
    if(sscanf(t,"%2d:%2d%n",&h,&min,&n)!=2||t[n]||h<0||h>23||min<0||min>59)return (time_t)-1;
    char b[64];int k=snprintf(b,sizeof b,"%02d %s %04d %02d:%02d:00 GMT",day,months[m-1],y,h,min);
    return k<0||(size_t)k>=sizeof b?(time_t)-1:curl_getdate(b,NULL);
}
static double km(double a,double b,double x,double y){
    const double rad=0.017453292519943295;double d=(x-a)*rad,e=(y-b)*rad;
    double h=sin(d/2)*sin(d/2)+cos(a*rad)*cos(x*rad)*sin(e/2)*sin(e/2);
    if(h>1)h=1;
    if(h<0)h=0;
    return 12742*asin(sqrt(h));
}
static time_t now_arg(const char *s){
    char *e;errno=0;intmax_t v=strtoimax(s,&e,10);if(errno||!*s||*e||v<0)return (time_t)-1;
    time_t t=(time_t)v;return (intmax_t)t==v?t:(time_t)-1;
}
int main(int argc,char **argv){
    if(argc>=2&&!strcmp(argv[1],"path")){
        if(argc>4)return 2;
        time_t now=argc>=3?now_arg(argv[2]):time(NULL);double lag=1;
        if(argc==4&&(!number(argv[3],&lag)||(lag!=1&&lag!=2)))return 2;
        if(now<7200)return 2;
        time_t t=now-(time_t)(lag*3600);struct tm *g=gmtime(&t);char path[80];
        if(!g||!strftime(path,sizeof path,"/airnow/%Y/%Y%m%d/HourlyAQObs_%Y%m%d%H.dat",g))return 2;
        puts(path);return 0;
    }
    double lat,lon,radius;time_t now=argc==5?now_arg(argv[4]):time(NULL);
    if((argc!=4&&argc!=5)||!number(argv[1],&lat)||fabs(lat)>90||!number(argv[2],&lon)||fabs(lon)>180||!number(argv[3],&radius)||radius<=0||radius>200||now<0)return 2;
    const char *poll[]={"PM2.5","OZONE","PM10","NO2","CO","SO2"};
    const int values[]={22,24,32,26,28,30}, aqis[]={16,14,15,17,-1,-1}, flags[]={20,18,19,21,-1,-1};
    struct chosen{int present;double distance,raw;time_t when;char site[CELL],id[CELL],units[CELL],aqi[CELL];} out[6]={0};
    char f[COLS][CELL],line[LINE];size_t budget=LIMIT;int rc;
    rc=read_line(line,&budget);
    const char *header[]={"AQSID","SiteName","Status","EPARegion","Latitude","Longitude","Elevation","GMTOffset","CountryCode","StateName","ValidDate","ValidTime","DataSource","ReportingArea_PipeDelimited","OZONE_AQI","PM10_AQI","PM25_AQI","NO2_AQI","OZONE_Measured","PM10_Measured","PM25_Measured","NO2_Measured","PM25","PM25_Unit","OZONE","OZONE_Unit","NO2","NO2_Unit","CO","CO_Unit","SO2","SO2_Unit","PM10","PM10_Unit"};
    if(rc!=1||!csv(line,f))return 2;
    for(size_t i=0;i<COLS;i++)if(strcmp(f[i],header[i]))return 2;
    while((rc=read_line(line,&budget))>0){
        if(!csv(line,f))return 2;
        if(strcmp(f[2],"Active")||strcmp(f[8],"US")||!safe(f[1])||!safe(f[0]))continue;
        double x,y;if(!number(f[4],&x)||fabs(x)>90||!number(f[5],&y)||fabs(y)>180)continue;
        double dist=km(lat,lon,x,y);if(dist>radius)continue;
        time_t when=stamp(f[10],f[11]);if(when<0||difftime(now,when)<3300||difftime(now,when)>10800)continue;
        for(size_t i=0;i<6;i++){
            double raw;if(flags[i]>=0&&strcmp(f[flags[i]],"1"))continue;
            if(!number(f[values[i]],&raw)||!safe(f[values[i]+1]))continue;
            /* Retain units and even negative instrument readings; do not invent zeros. */
            struct chosen *c=&out[i];
            if(c->present&&(dist>c->distance||(dist==c->distance&&when<=c->when)))continue;
            c->present=1;c->distance=dist;c->raw=raw;c->when=when;
            memcpy(c->site,f[1],strlen(f[1])+1);memcpy(c->id,f[0],strlen(f[0])+1);memcpy(c->units,f[values[i]+1],strlen(f[values[i]+1])+1);
            c->aqi[0]=0;if(aqis[i]>=0&&safe(f[aqis[i]])){double q;if(number(f[aqis[i]],&q)&&q>=0&&q<=500)memcpy(c->aqi,f[aqis[i]],strlen(f[aqis[i]])+1);}
        }
    }
    if(rc<0)return 2;
    int n=0;
    for(size_t i=0;i<6;i++){
        struct chosen *c=&out[i];if(!c->present)continue;
        char timestamp[40];struct tm *g=gmtime(&c->when);
        if(!g||!strftime(timestamp,sizeof timestamp,"%Y-%m-%d %H:%M UTC",g))return 2;
        printf("  %s %.3g %s",poll[i],c->raw,c->units);
        if(*c->aqi)printf(" (site AQI %s)",c->aqi);
        printf(" — %s [%s], %.1f km, hour beginning %s; preliminary observed AirNow\n",c->site,c->id,c->distance,timestamp);n++;
    }
    if(!n){fputs("No fresh measured pollutants in requested radius\n",stderr);return 1;}
    return (fflush(stdout)==EOF||ferror(stdout))?2:0;
}
