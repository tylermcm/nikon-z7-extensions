/* SPDX-License-Identifier: MIT. Custom Setting a15 Wide-area AF detection,
 * original Z7 C 3.80: the detection-side adapters.
 *
 * Ported from WonderLantern/wonder-lantern-z7 (MIT), commit 2f61604,
 * src/z7_extensions/features/wide_area_af_z7.S: cv_submit_wide_roi,
 * cv_wide_animal_stage, cv_wide_detection_window, cv_wide_video_window,
 * cv_keep_wide_subject, cv_route_wide_subject and af_validate_roi, kept
 * instruction for instruction. Only the way back differs: WonderLantern
 * patches ROM and resumes there with `ldr.w pc`; here the code runs from the
 * module's RAM copy of Nikon's function, so tools/gen_z7_wide_af_detect.py
 * turns each `resume 0xADDR` into a `b.w` to ADDR's place in that copy.
 * Calls to Nikon's helpers stay absolute (`call`). Labels stay local: the
 * blob is assembled without relocations and copied on the camera.
 * This file is assembled by the generator only; the module build includes
 * the bytes from wide_af_detect_spans.h.
 */
.equ z7_box_center, 0x10163abd
.equ z7_map_cv_center, 0x100731c1
.equ z7_submit_cv, 0x101e9219
.equ z7_detection_window, 0x100b8dc7
.equ z7_cv_state, 0xa255b0c4
.equ af_wide_l, 4
.equ af_auto, 6
.equ a4_face, 1
.equ a4_animal, 3

/* The request has unused bytes after its byte fields at +0x10 and +0x18.
 * The native job initializer copies the whole request to job +0x180. */
.equ cv_request_base, 0x180
.equ cv_roi_valid, 0x11
.equ cv_roi_x, 0x12
.equ cv_roi_y, 0x1a

.macro call address
    ldr r12, =\address
    blx r12
.endm

.macro require_subject_mode reg, fallback
    sub.w \reg, \reg, #a4_face
    cmp \reg, #(a4_animal - a4_face)
    bhi \fallback
.endm

/* At the native preview submit call, map the same frame's L rectangle
 * center through the stock AF-to-CV transform. Record the point on the
 * request before the scheduler takes its private copy. */
.p2align 2
.thumb_func
cv_submit_wide_roi:
    push.w {r4, r5, r6, r7, r8, lr}
    sub sp, #8
    mov r5, r2
    mov r7, r3
    mov r8, r6
    ldr.w r6, [r4, #0x130]
    ldrb.w r0, [r6, #0x20]
    cmp r0, #af_wide_l
    bne .Lcv_submit
    ldrb.w r0, [r6, #0x38]
    require_subject_mode r0, .Lcv_submit
    ldr r0, =z7_cv_state
    ldr.w r0, [r0, #0xf6c]
    cbz r0, .Lcv_submit
    add.w r0, r6, #0xe4
    bl af_validate_roi
    cbz r0, .Lcv_submit
    add.w r1, r6, #0xec
    ldrh r0, [r1]
    cbz r0, .Lcv_submit
    ldrh r0, [r1, #2]
    cbz r0, .Lcv_submit
    ldr r3, [r4, #0x74]
    cbz r3, .Lcv_submit
    ldrh r0, [r3, #0x22]
    cbz r0, .Lcv_submit
    ldrh r0, [r3, #0x24]
    cbz r0, .Lcv_submit
    add.w r0, r6, #0xe4
    add r1, sp, #4
    call z7_box_center
    add r0, sp, #4
    str r0, [sp]
    mov r2, r0
    mov r0, r4
    add.w r1, r6, #0xec
    ldr r3, [r4, #0x74]
    adds r3, #0x22
    call z7_map_cv_center
    ldrh.w r0, [sp, #4]
    ldrh.w r1, [sp, #6]
    strh r0, [r5, #cv_roi_x]
    strh r1, [r5, #cv_roi_y]
    movs r0, #1
    strb r0, [r5, #cv_roi_valid]
.Lcv_submit:
    mov r0, r8
    ldr r1, [r4, #8]
    mov r2, r5
    mov r3, r7
    call z7_submit_cv
    add sp, #8
    pop.w {r4, r5, r6, r7, r8, lr}
    resume 0x10073f9b

/* This site is reached only when the frame a4 mode is animal. Let wide L
 * select native CV job 0x206 when CV processing is enabled for the frame. */
.p2align 2
.thumb_func
cv_wide_animal_stage:
    cmp r0, #af_auto
    beq .Lcv_animal_stage
    cmp r0, #af_wide_l
    bne .Lcv_animal_original
    ldr.w r12, [r5, #0xf6c]
    cmp r12, #0
    beq .Lcv_animal_original
.Lcv_animal_stage:
    resume 0x10073d1f
.Lcv_animal_original:
    resume 0x10073d03

/* Keep the native size and replace the center before calculating the
 * buffer subwindow. Requests without a point use the stock center. */
.p2align 2
.thumb_func
cv_wide_detection_window:
    push {r0, r1, r2, r3, r4, lr}
    call z7_detection_window
    ldr r0, [sp]
    ldrb.w r1, [r0, #(cv_request_base + cv_roi_valid)]
    cmp r1, #1
    bne .Lcv_window_return
    ldr r2, [sp, #8]
    ldrh.w r1, [r0, #(cv_request_base + cv_roi_x)]
    strh r1, [r2]
    ldrh.w r1, [r0, #(cv_request_base + cv_roi_y)]
    strh r1, [r2, #2]
.Lcv_window_return:
    pop.w {r0, r1, r2, r3, r4, lr}
    resume 0x100b8f17

/* Include wide-area subject detection in the native video window-size decision. */
.p2align 2
.thumb_func
cv_wide_video_window:
    cmp r1, #af_auto
    beq .Lcv_video_subject
    cmp r1, #af_wide_l
    bne .Lcv_video_normal
    ldrb.w r12, [r0, #0x38]
    require_subject_mode r12, .Lcv_video_normal
.Lcv_video_subject:
    resume 0x100b734f
.Lcv_video_normal:
    resume 0x100b7353

/* Preserve native subject processing across successive wide-area frames. */
.p2align 2
.thumb_func
cv_keep_wide_subject:
    cmp r5, #af_auto
    beq .Lcv_keep_subject
    cmp r5, #af_wide_l
    bne .Lcv_reset_subject
    ldr.w r12, [r2, #0xf6c]
    cmp r12, #0
    beq .Lcv_reset_subject
    ldr.w r12, [r0, #0x1c]
    ldr.w r12, [r12, #0x130]
    ldrb.w r12, [r12, #0x38]
    require_subject_mode r12, .Lcv_reset_subject
.Lcv_keep_subject:
    resume 0x100bb25b
.Lcv_reset_subject:
    resume 0x100bb247

/* The native candidate promotion already checked the CV enable bit. */
.p2align 2
.thumb_func
cv_route_wide_subject:
    cmp r0, #af_auto
    beq .Lcv_route_subject
    cmp r0, #af_wide_l
    bne .Lcv_route_background
    ldr.w r12, [r5, #0x1c]
    ldr.w r12, [r12, #0x130]
    ldrb.w r12, [r12, #0x38]
    require_subject_mode r12, .Lcv_route_background
.Lcv_route_subject:
    resume 0x100bb315
.Lcv_route_background:
    resume 0x100bb2bd

/* Return the input pointer if the native signed XYXY rectangle has area. */
.p2align 1
af_validate_roi:
    cbz r0, .Linvalid_roi
    ldrsh.w r2, [r0]
    ldrsh.w r3, [r0, #4]
    cmp r2, r3
    bge .Linvalid_roi
    ldrsh.w r2, [r0, #2]
    ldrsh.w r3, [r0, #6]
    cmp r2, r3
    bge .Linvalid_roi
    bx lr
.Linvalid_roi:
    movs r0, #0
    bx lr
.ltorg
