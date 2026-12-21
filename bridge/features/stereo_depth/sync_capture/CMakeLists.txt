# Builds on the Thor only (needs NVIDIA's Argus, from /usr/src/jetson_multimedia_api):
#   mkdir -p build && cd build && cmake .. && make
cmake_minimum_required(VERSION 3.16)
project(h2_sync_capture CXX)

set(CMAKE_CXX_STANDARD 17)
set(MULTIMEDIA_API /usr/src/jetson_multimedia_api CACHE PATH "NVIDIA's Jetson Multimedia API")

find_path(ARGUS_INCLUDE_DIR Argus/Argus.h HINTS ${MULTIMEDIA_API}/argus/include REQUIRED)
# the socket client talks to nvargus-daemon, like every other camera program on the Thor
find_library(ARGUS_LIBRARY nvargus_socketclient HINTS /usr/lib/${CMAKE_LIBRARY_ARCHITECTURE}/tegra REQUIRED)

add_executable(stereo_times stereo_times.cpp)
target_include_directories(stereo_times PRIVATE ${ARGUS_INCLUDE_DIR})
target_link_libraries(stereo_times PRIVATE ${ARGUS_LIBRARY})

find_package(Threads REQUIRED)
add_executable(stereo_record stereo_record.cpp)
target_include_directories(stereo_record PRIVATE ${ARGUS_INCLUDE_DIR})
target_link_libraries(stereo_record PRIVATE ${ARGUS_LIBRARY} Threads::Threads)
