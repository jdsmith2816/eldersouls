# Dev only: tools/dev/dev_profiles.py installs it into "Elder Souls VM Watch (dev)". It never ships.
es_add_plugin(vm-watch
	NAME "ElderSoulsVMWatch"
	OUTPUT "ElderSoulsVMWatch"
	VERSION 1.0.0
	SOURCES src/main.cpp src/WriterWatch.cpp src/WaterWatch.cpp)
target_link_libraries(vm-watch PRIVATE dbghelp)

add_executable(vm-watch-test EXCLUDE_FROM_ALL tests/scan_test.cpp)
target_include_directories(vm-watch-test PRIVATE src)
target_compile_options(vm-watch-test PRIVATE /W4 /permissive- /utf-8 /EHsc)
target_compile_definitions(vm-watch-test PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
target_link_libraries(vm-watch-test PRIVATE dbghelp)

add_executable(vm-watch-writer-test EXCLUDE_FROM_ALL tests/writer_test.cpp src/WriterWatch.cpp)
target_include_directories(vm-watch-writer-test PRIVATE src)
target_compile_options(vm-watch-writer-test PRIVATE /W4 /permissive- /utf-8 /EHsc)
target_compile_definitions(vm-watch-writer-test PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)

add_executable(vm-watch-water-test EXCLUDE_FROM_ALL tests/water_test.cpp)
target_include_directories(vm-watch-water-test PRIVATE src)
target_compile_options(vm-watch-water-test PRIVATE /W4 /permissive- /utf-8 /EHsc)
target_compile_definitions(vm-watch-water-test PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
