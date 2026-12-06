es_add_plugin(menu-camera
	NAME "ElderSoulsMenuCamera"
	OUTPUT "ElderSoulsMenuCamera"
	VERSION 1.0.0
	SOURCES src/main.cpp)

install(FILES ElderSoulsMenuCamera.ini DESTINATION ElderSoulsMenuCamera/SKSE/Plugins)

add_executable(menu-camera-readiness-test EXCLUDE_FROM_ALL tests/readiness.cpp)
target_include_directories(menu-camera-readiness-test PRIVATE src)
