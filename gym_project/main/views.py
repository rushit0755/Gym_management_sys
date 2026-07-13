from django.shortcuts import render,redirect
from django.template.loader import get_template
from django.core import serializers
from django.http import JsonResponse,HttpResponse
from django.db.models import Count
from . import models
from . import forms
import stripe
from django.contrib.auth import logout
import os

from datetime import timedelta

# SignUp
def signup(request):
	msg=None
	if request.method=='POST':
		form=forms.SignUp(request.POST)
		if form.is_valid():
			form.save()
			msg='Thank you for register.'
	form=forms.SignUp
	return render(request, 'registration/signup.html',{'form':form,'msg':msg})

# Home Page
def home(request):
	banners=models.Banners.objects.all()
	services=models.Service.objects.all()[:3]
	gimgs=models.GalleryImage.objects.all().order_by('-id')[:9]
	return render(request, 'home.html',{'banners':banners,'services':services,'gimgs':gimgs})

# PageDetail
def page_detail(request,id):
	page=models.Page.objects.get(id=id)
	return render(request, 'page.html',{'page':page})



# Contact
def contact_page(request):
	return render(request, 'contact_us.html')

# Enquiry
def enquiry(request):
	msg=''
	if request.method=='POST':
		form=forms.EnquiryForm(request.POST)
		if form.is_valid():
			form.save()
			msg='Data has been saved'
	form=forms.EnquiryForm
	return render(request, 'enquiry.html',{'form':form,'msg':msg})


# Show galleries
def gallery(request):
	gallery=models.Gallery.objects.all().order_by('-id')
	return render(request, 'gallery.html',{'gallerys':gallery})

# Feedback Page
def feedback_send(request):
	msg = None
	if request.method == 'POST':
		name = request.POST.get('name')
		email = request.POST.get('email')
		message = request.POST.get('msg') or request.POST.get('message')
		if name and email and message:
			models.Feedback.objects.create(name=name, email=email, message=message)
			msg = 'Thank you for your feedback! It has been submitted successfully.'
		else:
			msg = 'Please fill out all fields.'
	return render(request, 'feedback.html', {'msg': msg})
# Show gallery photos
def gallery_detail(request,id):
	gallery=models.Gallery.objects.get(id=id)
	gallery_imgs=models.GalleryImage.objects.filter(gallery=gallery).order_by('-id')
	return render(request, 'gallery_imgs.html',{'gallery_imgs':gallery_imgs,'gallery':gallery})


# Subscription Plans
def pricing(request):
	pricing=models.SubPlan.objects.annotate(total_members=Count('subscription__id')).all().order_by('price')
	dfeatures=models.SubPlanFeature.objects.all();
	return render(request, 'pricing.html',{'plans':pricing,'dfeatures':dfeatures})




from django.contrib.auth.decorators import login_required

# Checkout
@login_required
def checkout(request,plan_id):
	planDetail=models.SubPlan.objects.get(pk=plan_id)
	return render(request, 'checkout.html',{'plan':planDetail})

stripe.api_key = os.getenv("STRIPE_SECRET_KEY")
@login_required
def checkout_session(request,plan_id):
	plan=models.SubPlan.objects.get(pk=plan_id)
	
	# Get selected months from POST
	qty_months = 1
	if request.method == 'POST':
		try:
			qty_months = int(request.POST.get('validity_months', 1))
		except ValueError:
			qty_months = 1
			
	# Calculate original price for that period
	price = plan.price * qty_months
	
	# Check if there is a discount for this number of months
	discount = plan.plandiscount_set.filter(total_months=qty_months).first()
	if discount:
		discount_amt = (price * discount.total_discount) / 100
		price = price - discount_amt
	
	price = int(price)
	
	# Check payment mode (real Stripe vs local sandbox)
	payment_mode = request.POST.get('payment_mode', 'stripe')
	if payment_mode == 'sandbox' or not stripe.api_key:
		import uuid
		mock_session_id = f"mock_{uuid.uuid4().hex}"
		return redirect(f"/pay_success?session_id={mock_session_id}&plan_id={plan.id}&months={qty_months}")
		
	try:
		host = request.get_host()
		protocol = 'https' if request.is_secure() else 'http'
		success_url = f"{protocol}://{host}/pay_success?session_id={{CHECKOUT_SESSION_ID}}&months={qty_months}"
		cancel_url = f"{protocol}://{host}/pay_cancel"
		
		session=stripe.checkout.Session.create(
			payment_method_types=['card'],
			line_items=[{
		      'price_data': {
		        'currency': 'inr',
		        'product_data': {
		          'name': f"{plan.title} - {qty_months} Month(s)",
		        },
		        'unit_amount': price*100,
		      },
		      'quantity': 1,
		    }],
		    mode='payment',
		    success_url=success_url,
		    cancel_url=cancel_url,
		    client_reference_id=plan_id
		)
		return redirect(session.url, code=303)
	except Exception as e:
		import uuid
		mock_session_id = f"mock_{uuid.uuid4().hex}"
		return redirect(f"/pay_success?session_id={mock_session_id}&plan_id={plan.id}&months={qty_months}")

# Success
from django.core.mail import EmailMessage

@login_required
def pay_success(request):
	session_id = request.GET.get('session_id', '')
	qty_months = 1
	try:
		qty_months = int(request.GET.get('months', 1))
	except ValueError:
		qty_months = 1
		
	if session_id.startswith('mock_'):
		plan_id = request.GET.get('plan_id')
		plan = models.SubPlan.objects.get(pk=plan_id)
		price = plan.price * qty_months
		discount = plan.plandiscount_set.filter(total_months=qty_months).first()
		if discount:
			discount_amt = (price * discount.total_discount) / 100
			price = price - discount_amt
		price = int(price)
	else:
		try:
			session = stripe.checkout.Session.retrieve(session_id)
			plan_id = session.client_reference_id
			plan = models.SubPlan.objects.get(pk=plan_id)
			price = session.amount_total / 100
		except Exception:
			plan_id = request.GET.get('plan_id')
			if plan_id:
				plan = models.SubPlan.objects.get(pk=plan_id)
			else:
				plan = models.SubPlan.objects.first()
			price = plan.price * qty_months
			discount = plan.plandiscount_set.filter(total_months=qty_months).first()
			if discount:
				discount_amt = (price * discount.total_discount) / 100
				price = price - discount_amt
			price = int(price)
			
	models.Subscription.objects.create(
		plan=plan,
		user=request.user,
		price=str(price),
		total_months=qty_months
	)
	
	try:
		subject='Order Email'
		html_content=get_template('orderemail.html').render({'title':plan.title, 'price': price, 'months': qty_months})
		from_email='codeartisanlab2607@gmail.com'
		msg = EmailMessage(subject, html_content, from_email, [request.user.email])
		msg.content_subtype = "html"
		msg.send()
	except Exception:
		pass

	return render(request, 'success.html', {'plan': plan, 'price': price, 'months': qty_months})

# Cancel
@login_required
def pay_cancel(request):
	return render(request, 'cancel.html')

# User Dashboard Section Start
@login_required
def user_dashboard(request):
	current_plan=models.Subscription.objects.filter(user=request.user).order_by('-id').first()
	my_trainer=models.AssignSubscriber.objects.filter(user=request.user).first()
	
	enddate=None
	if current_plan:
		months = getattr(current_plan, 'total_months', 1)
		if not months:
			months = 1
		validity_days = current_plan.plan.validity_days if (current_plan.plan and current_plan.plan.validity_days) else 30
		enddate=current_plan.reg_date+timedelta(days=validity_days * months)

	# Notification
	data=models.Notify.objects.all().order_by('-id')
	notifStatus=False
	jsonData=[]
	totalUnread=0
	for d in data:
		try:
			notifStatusData=models.NotifUserStatus.objects.get(user=request.user,notif=d)
			if notifStatusData:
				notifStatus=True
		except models.NotifUserStatus.DoesNotExist:
			notifStatus=False
		if not notifStatus:
			totalUnread=totalUnread+1

	return render(request, 'user/dashboard.html',{
		'current_plan':current_plan,
		'my_trainer':my_trainer,
		'total_unread':totalUnread,
		'enddate':enddate
	})

# Edit Form
def update_profile(request):
	msg=None
	if request.method=='POST':
		form=forms.ProfileForm(request.POST,instance=request.user)
		if form.is_valid():
			form.save()
			msg='Data has been saved'
	form=forms.ProfileForm(instance=request.user)
	return render(request, 'user/update-profile.html',{'form':form,'msg':msg})

# trainer login
def trainerlogin(request):
	msg=''
	if request.method=='POST':
		username=request.POST['username']
		pwd=request.POST['pwd']
		trainer=models.Trainer.objects.filter(username=username,pwd=pwd).count()
		if trainer > 0:
			trainer=models.Trainer.objects.filter(username=username,pwd=pwd).first()
			request.session['trainerLogin']=True
			request.session['trainerid']=trainer.id
			return redirect('/trainer_dashboard')
		else:
			msg='Invalid!!'
	form=forms.TrainerLoginForm
	return render(request, 'trainer/login.html',{'form':form,'msg':msg})

# Trainer Logout
def trainerlogout(request):
	del request.session['trainerLogin']
	return redirect('/trainerlogin')

# Trainer Dashboard
def trainer_dashboard(request):
	return render(request, 'trainer/dashboard.html')

# Trainer Profile
def trainer_profile(request):
	t_id=request.session['trainerid']
	trainer=models.Trainer.objects.get(pk=t_id)
	msg=None
	if request.method=='POST':
		form=forms.TrainerProfileForm(request.POST,request.FILES,instance=trainer)
		if form.is_valid():
			form.save()
			msg='Profile has been updated'
	form=forms.TrainerProfileForm(instance=trainer)
	return render(request, 'trainer/profile.html',{'form':form,'msg':msg})

# Notifications
def notifs(request):
	data=models.Notify.objects.all().order_by('-id')
	return render(request, 'notifs.html')

# Get All Notifications
def get_notifs(request):
	data=models.Notify.objects.all().order_by('-id')
	notifStatus=False
	jsonData=[]
	totalUnread=0
	for d in data:
		try:
			notifStatusData=models.NotifUserStatus.objects.get(user=request.user,notif=d)
			if notifStatusData:
				notifStatus=True
		except models.NotifUserStatus.DoesNotExist:
			notifStatus=False
		if not notifStatus:
			totalUnread=totalUnread+1
		jsonData.append({
				'pk':d.id,
				'notify_detail':d.notify_detail,
				'notifStatus':notifStatus
			})
	# jsonData=serializers.serialize('json', data)
	return JsonResponse({'data':jsonData,'totalUnread':totalUnread})

# Mark Read By user
def mark_read_notif(request):
	notif=request.GET['notif']
	notif=models.Notify.objects.get(pk=notif)
	user=request.user
	models.NotifUserStatus.objects.create(notif=notif,user=user,status=True)
	return JsonResponse({'bool':True})

# Trainer Subscribers
def trainer_subscribers(request):
	trainer=models.Trainer.objects.get(pk=request.session['trainerid'])
	trainer_subs=models.AssignSubscriber.objects.filter(trainer=trainer).order_by('-id')
	return render(request, 'trainer/trainer_subscribers.html',{'trainer_subs':trainer_subs})

# Trainer Payments
def trainer_payments(request):
	trainer=models.Trainer.objects.get(pk=request.session['trainerid'])
	trainer_pays=models.TrainerSalary.objects.filter(trainer=trainer).order_by('-id')
	return render(request, 'trainer/trainer_payments.html',{'trainer_pays':trainer_pays})

# Trainer Change Password
def trainer_changepassword(request):
	msg=None
	if request.method=='POST':
		new_password=request.POST['new_password']
		updateRes=models.Trainer.objects.filter(pk=request.session['trainerid']).update(pwd=new_password)
		if updateRes:
			del request.session['trainerLogin']
			return redirect('/trainerlogin')
		else:
			msg='Something is wrong!!'
	form=forms.TrainerChangePassword
	return render(request, 'trainer/trainer_changepassword.html',{'form':form})

# Trainer Notifications
def trainer_notifs(request):
	data=models.TrainerNotification.objects.all().order_by('-id')
	trainer=models.Trainer.objects.get(id=request.session['trainerid'])
	jsonData=[]
	totalUnread=0
	for d in data:
		try:
			notifStatusData=models.NotifTrainerStatus.objects.get(trainer=trainer,notif=d)
			if notifStatusData:
				notifStatus=True
		except models.NotifTrainerStatus.DoesNotExist:
			notifStatus=False
		if not notifStatus:
			totalUnread=totalUnread+1
		jsonData.append({
			'pk':d.id,
			'notify_detail':d.notif_msg,
			'notifStatus':notifStatus
		})
	return render(request, 'trainer/notifs.html',{'notifs':jsonData,'totalUnread':totalUnread})

# Mark Read By trainer
def mark_read_trainer_notif(request):
	notif=request.GET['notif']
	notif=models.TrainerNotification.objects.get(pk=notif)
	trainer=models.Trainer.objects.get(id=request.session['trainerid'])
	models.NotifTrainerStatus.objects.create(notif=notif,trainer=trainer,status=True)

	# Count Unread
	totalUnread=0
	data=models.TrainerNotification.objects.all().order_by('-id')
	for d in data:
		try:
			notifStatusData=models.NotifTrainerStatus.objects.get(trainer=trainer,notif=d)
			if notifStatusData:
				notifStatus=True
		except models.NotifTrainerStatus.DoesNotExist:
			notifStatus=False
		if not notifStatus:
			totalUnread=totalUnread+1

	return JsonResponse({'bool':True,'totalUnread':totalUnread})

# Trainer Messages
def trainer_msgs(request):
	data=models.TrainerMsg.objects.all().order_by('-id')
	return render(request, 'trainer/msgs.html',{'msgs':data})

# Report for user
def report_for_user(request):
	trainer=models.Trainer.objects.get(id=request.session['trainerid'])
	msg=''
	if request.method=='POST':
		form=forms.ReportForUserForm(request.POST)
		if form.is_valid():
			new_form=form.save(commit=False)
			new_form.report_from_trainer=trainer
			new_form.save()
			msg='Data has been saved'
		else:
			msg='Invalid Response!!'
	form=forms.ReportForUserForm
	return render(request, 'report_for_user.html',{'form':form,'msg':msg})

# Report for trainer
def report_for_trainer(request):
	user=request.user
	msg=''
	if request.method=='POST':
		form=forms.ReportForTrainerForm(request.POST)
		if form.is_valid():
			new_form=form.save(commit=False)
			new_form.report_from_user=user
			new_form.save()
			msg='Data has been saved'
		else:
			msg='Invalid Response!!'
	form=forms.ReportForTrainerForm
	return render(request, 'report_for_trainer.html',{'form':form,'msg':msg})

def logout_view(request):
    logout(request)
    return redirect('home') 