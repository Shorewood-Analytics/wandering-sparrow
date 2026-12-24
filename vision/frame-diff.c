/* Deterministic read-only visual delta for trusted, already captured P6 images.
 * No desktop capture, permission changes, GPU requirement, or AI. */
#if defined(__APPLE__)
#define _DARWIN_C_SOURCE 1
#endif
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <inttypes.h>
#include <string.h>
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/stat.h>
#include <ctype.h>
#define MAX_FILE (64U*1024U*1024U)
#define MAX_DIM 8192U
#define TILE 64U
#define MAX_TILE_LIST 256U
struct image{FILE*f;struct stat initial;size_t width,height,raster;};
static int number(const char*s,size_t lo,size_t hi,size_t*out){
    if(!s||!*s||strlen(s)>8||strspn(s,"0123456789")!=strlen(s))return 0;
    errno=0;char*end;uintmax_t x=strtoumax(s,&end,10);if(errno||*end||x<lo||x>hi)return 0;*out=(size_t)x;return 1;
}
/* Strict bounded P6 token parser. Consume exactly one delimiter after maxval. */
static int token(FILE*f,char*out,size_t cap,size_t*budget){
    int c;size_t n=0;
    for(;;){
        if(!*budget)return 0;
        c=fgetc(f);(*budget)--;
        if(c==EOF)return 0;
        if(c=='#'){
            do{if(!*budget)return 0;c=fgetc(f);(*budget)--;if(c==EOF)return 0;}while(c!='\n');
            continue;
        }
        if(!isspace((unsigned char)c))break;
    }
    while(!isspace((unsigned char)c)){
        if(c==EOF||c<33||c>126||n+1>=cap||!*budget)return 0;
        out[n++]=(char)c;c=fgetc(f);(*budget)--;
    }
    if(c=='\r'){
        int d=fgetc(f);if(!*budget)return 0;(*budget)--;
        if(d!='\n')return 0;
    }
    out[n]=0;return n>0;
}
static int open_image(const char*path,struct image*im){
    int fd=open(path,O_RDONLY|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC);if(fd<0)return 0;
    if(fstat(fd,&im->initial)||!S_ISREG(im->initial.st_mode)||im->initial.st_size<=0||(uintmax_t)im->initial.st_size>MAX_FILE){close(fd);return 0;}
    im->f=fdopen(fd,"rb");if(!im->f){close(fd);return 0;}
    size_t budget=4096,maxval=0;char t[32];
    if(!token(im->f,t,sizeof t,&budget)||strcmp(t,"P6")||!token(im->f,t,sizeof t,&budget)||!number(t,1,MAX_DIM,&im->width)||
       !token(im->f,t,sizeof t,&budget)||!number(t,1,MAX_DIM,&im->height)||
       !token(im->f,t,sizeof t,&budget)||!number(t,255,255,&maxval))return 0;
    if(im->width>MAX_FILE/3/im->height)return 0;
    im->raster=im->width*im->height*3;
    off_t position=ftello(im->f);return position>=0&&(uintmax_t)position+im->raster==(uintmax_t)im->initial.st_size;
}
static int unchanged(struct image*im){
    struct stat now;
    if(fstat(fileno(im->f),&now)<0)return 0;
#if defined(__APPLE__)
#define MTIME st_mtimespec
#define CTIME st_ctimespec
#else
#define MTIME st_mtim
#define CTIME st_ctim
#endif
    return now.st_dev==im->initial.st_dev&&now.st_ino==im->initial.st_ino&&now.st_size==im->initial.st_size&&
       now.MTIME.tv_sec==im->initial.MTIME.tv_sec&&now.MTIME.tv_nsec==im->initial.MTIME.tv_nsec&&
       now.CTIME.tv_sec==im->initial.CTIME.tv_sec&&now.CTIME.tv_nsec==im->initial.CTIME.tv_nsec;
}
int main(int argc,char**argv){
    size_t threshold=0;struct image a={0},b={0};unsigned char *ra=NULL,*rb=NULL;uint32_t*tiles=NULL;int rc=2;
    if((argc!=3&&argc!=4)||(argc==4&&!number(argv[3],0,255,&threshold))){fputs("usage: frame-diff BEFORE.ppm AFTER.ppm [CHANNEL_THRESHOLD 0..255]\n",stderr);return 2;}
    if(!open_image(argv[1],&a)||!open_image(argv[2],&b)||a.width!=b.width||a.height!=b.height){fputs("invalid or mismatched bounded P6 images\n",stderr);goto done;}
    size_t w=a.width,h=a.height,row=w*3,tx=(w+TILE-1)/TILE,ty=(h+TILE-1)/TILE;
    ra=malloc(row);rb=malloc(row);tiles=calloc(tx*ty,sizeof *tiles);if(!ra||!rb||!tiles)goto done;
    uint64_t changed=0;size_t left=w,right=0,top=h,bottom=0;
    for(size_t y=0;y<h;y++){
        if(fread(ra,1,row,a.f)!=row||fread(rb,1,row,b.f)!=row)goto done;
        /* Most screenshot rows are unchanged; libc can compare them in bulk. */
        if(memcmp(ra,rb,row)==0)continue;
        for(size_t x=0;x<w;x++){
            size_t i=x*3;int hit=0;
            for(size_t c=0;c<3;c++){int d=(int)ra[i+c]-(int)rb[i+c];if(d<0)d=-d;if((size_t)d>threshold)hit=1;}
            if(hit){changed++;if(x<left)left=x;if(x>right)right=x;if(y<top)top=y;if(y>bottom)bottom=y;tiles[(y/TILE)*tx+x/TILE]++;}
        }
    }
    if(!unchanged(&a)||!unchanged(&b)){fputs("source changed during comparison\n",stderr);goto done;}
    size_t tile_count=0;for(size_t i=0;i<tx*ty;i++)if(tiles[i])tile_count++;
    if(printf("{\"width\":%zu,\"height\":%zu,\"threshold\":%zu,\"changed_pixels\":%" PRIu64 ",\"total_pixels\":%zu,\"bounds\":",w,h,threshold,changed,w*h)<0)goto done;
    if(changed){if(printf("{\"x\":%zu,\"y\":%zu,\"width\":%zu,\"height\":%zu}",left,top,right-left+1,bottom-top+1)<0)goto done;}
    else if(fputs("null",stdout)==EOF)goto done;
    if(printf(",\"tile_count\":%zu,\"tile_list_complete\":%s,\"tiles\":[",tile_count,tile_count<=MAX_TILE_LIST?"true":"false")<0)goto done;
    size_t printed=0;
    for(size_t i=0;i<tx*ty&&printed<MAX_TILE_LIST;i++)if(tiles[i]){
        if(printf("%s{\"x\":%zu,\"y\":%zu,\"changed\":%" PRIu32 "}",printed?",":"",(i%tx)*TILE,(i/tx)*TILE,tiles[i])<0)goto done;
        printed++;
    }
    if(fputs("]}\n",stdout)==EOF||fflush(stdout)==EOF||ferror(stdout))goto done;
    rc=0;
done:
    if(a.f)fclose(a.f);
    if(b.f)fclose(b.f);
    free(ra);free(rb);free(tiles);return rc;
}
