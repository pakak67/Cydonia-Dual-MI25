// Standalone, single-device pinned transfers. No peer access or model load.
#include <hip/hip_runtime.h>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>
#include <algorithm>
#define CK(call) do { hipError_t rc=(call); if(rc!=hipSuccess){fprintf(stderr,"%s: %s\n",#call,hipGetErrorString(rc)); return 1;} }while(0)
int main(){
    int n=0; CK(hipGetDeviceCount(&n)); if(n!=2) return 2;
    for(int i=0;i<n;++i){
        CK(hipSetDevice(i)); hipDeviceProp_t prop{};
        CK(hipGetDeviceProperties(&prop,i));
        char bdf[64]={}; CK(hipDeviceGetPCIBusId(bdf,sizeof bdf,i));
        printf("device %d %s %s cu=%d\n",i,bdf,prop.gcnArchName,prop.multiProcessorCount);
        if(prop.multiProcessorCount!=64 || strncmp(prop.gcnArchName,"gfx900",6) || strcmp(bdf,i?"0000:09:00.0":"0000:06:00.0")) return 3;
        const size_t bytes=32u<<20;
        void *gpu=nullptr,*cpu=nullptr;
        CK(hipHostMalloc(&cpu,bytes)); CK(hipMalloc(&gpu,bytes)); memset(cpu,0xa5,bytes);
        for(int d=0;d<2;d++){
            if(d) memset(cpu,0,bytes);
            std::vector<double> rates;
            for(int j=0;j<36;j++){
                if(std::ifstream("/var/lib/study/HALT"))return 4;
                const auto start=std::chrono::steady_clock::now();
                CK(hipMemcpy(d?cpu:gpu,d?gpu:cpu,bytes,d?hipMemcpyDeviceToHost:hipMemcpyHostToDevice));
                const double sec=std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
                if(j>=3) rates.push_back(bytes/1e9/sec);
            }
            std::sort(rates.begin(),rates.end());
            printf("%s %s median %.3f GB/s\n",bdf,d?"D2H":"H2D",rates[rates.size()/2]);fflush(stdout);
        }
        if(!std::all_of((unsigned char*)cpu,(unsigned char*)cpu+bytes,[](unsigned char b){return b==0xa5;}))return 5;
        CK(hipFree(gpu)); CK(hipHostFree(cpu));
    }
}
