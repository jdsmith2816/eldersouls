es_add_plugin(elder-souls-death
	NAME "ElderSoulsDeath"
	OUTPUT "ElderSoulsDeath"
	VERSION 1.0.0
	SOURCES src/main.cpp src/EntryWarnings.cpp src/DeathPresentation.cpp src/StageConfirms.cpp)

option(ES_DEATH_DIAGNOSTICS "Build the dev-only RecoverySnapshot Papyrus probe" OFF)
file(READ "${CMAKE_CURRENT_SOURCE_DIR}/scripts/Source/ESDeathNative.psc" ES_DEATH_NATIVE_SOURCE)
if(ES_DEATH_DIAGNOSTICS)
	target_compile_definitions(elder-souls-death PRIVATE ES_DEATH_DIAGNOSTICS)
	string(APPEND ES_DEATH_NATIVE_SOURCE "\nString Function RecoverySnapshot() Global Native\n")
	string(APPEND ES_DEATH_NATIVE_SOURCE "Bool Function RecoveryProbe(Bool removeRagdoll, Bool releaseCollapse) Global Native\n")
	string(APPEND ES_DEATH_NATIVE_SOURCE "Int Function QueuePresentationProbe(Int cameraState) Global Native\n")
	string(APPEND ES_DEATH_NATIVE_SOURCE "String Function ReadPresentationProbe(Int request) Global Native\n")
	string(APPEND ES_DEATH_NATIVE_SOURCE "Bool Function TryPairedIdle(Actor actor, String idleName, ObjectReference target) Global Native\n")
	string(APPEND ES_DEATH_NATIVE_SOURCE "Bool Function TryDecapitate(Actor actor) Global Native\n")
endif()
file(GENERATE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/scripts/Source/ESDeathNative.psc"
	CONTENT "${ES_DEATH_NATIVE_SOURCE}")

# The realm domain index test runs against the generated table before every plugin build; a failure stops the build.
add_executable(elder-souls-death-domain-test tests/DomainIndexTest.cpp)
target_include_directories(elder-souls-death-domain-test PRIVATE src)
target_compile_options(elder-souls-death-domain-test PRIVATE /W4 /permissive- /utf-8 /EHsc)
add_custom_command(TARGET elder-souls-death-domain-test POST_BUILD
	COMMAND elder-souls-death-domain-test
	VERBATIM)
add_dependencies(elder-souls-death elder-souls-death-domain-test)

# The bed activation rules test runs the same way.
add_executable(elder-souls-death-bed-test tests/BedActivationTest.cpp)
target_include_directories(elder-souls-death-bed-test PRIVATE src)
target_compile_options(elder-souls-death-bed-test PRIVATE /W4 /permissive- /utf-8 /EHsc)
add_custom_command(TARGET elder-souls-death-bed-test POST_BUILD
	COMMAND elder-souls-death-bed-test
	VERBATIM)
add_dependencies(elder-souls-death elder-souls-death-bed-test)

# The quest running rule test runs the same way.
add_executable(elder-souls-death-quest-test tests/QuestRunningTest.cpp)
target_include_directories(elder-souls-death-quest-test PRIVATE src)
target_compile_options(elder-souls-death-quest-test PRIVATE /W4 /permissive- /utf-8 /EHsc)
add_custom_command(TARGET elder-souls-death-quest-test POST_BUILD
	COMMAND elder-souls-death-quest-test
	VERBATIM)
add_dependencies(elder-souls-death elder-souls-death-quest-test)

# The start-gate predicate test runs the same way.
add_executable(elder-souls-death-start-gate-test tests/StartGateTest.cpp)
target_include_directories(elder-souls-death-start-gate-test PRIVATE src)
target_compile_options(elder-souls-death-start-gate-test PRIVATE /W4 /permissive- /utf-8 /EHsc)
add_custom_command(TARGET elder-souls-death-start-gate-test POST_BUILD
	COMMAND elder-souls-death-start-gate-test
	VERBATIM)
add_dependencies(elder-souls-death elder-souls-death-start-gate-test)

# The realm-policy predicate test runs the same way.
add_executable(elder-souls-death-policy-test tests/PolicyEvalTest.cpp)
target_include_directories(elder-souls-death-policy-test PRIVATE src)
target_compile_options(elder-souls-death-policy-test PRIVATE /W4 /permissive- /utf-8 /EHsc)
add_custom_command(TARGET elder-souls-death-policy-test POST_BUILD
	COMMAND elder-souls-death-policy-test
	VERBATIM)
add_dependencies(elder-souls-death elder-souls-death-policy-test)

install(FILES "${CMAKE_CURRENT_BINARY_DIR}/scripts/Source/ESDeathNative.psc"
	DESTINATION "ElderSoulsDeath/Scripts/Source")

install(FILES ElderSoulsDeath.ini
	DESTINATION "ElderSoulsDeath/SKSE/Plugins")
